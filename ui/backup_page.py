"""
Backup page: server profiles / quick connect, SQL Server discovery,
connection panel, database selection (search/filter/details), backup
settings, and a live progress/log section. All business logic (connecting,
listing databases, running backups) is delegated unchanged to
core.connection / core.backup_engine - this module is purely presentation
and orchestration. All user-visible text is looked up through core.i18n.t().
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.backup_engine import BackupOptions, BackupWorker
from core.connection import ConnectionConfig, ConnectionError_, DatabaseInfo, SqlServerConnection
from core.discovery import DiscoveredServer, DiscoveryWorker
from core.history import BackupHistoryRecord, BackupHistoryStore
from core.i18n import t
from core.logger import get_logger
from core.profiles import ProfileStore, ServerProfile
from core.settings import AppSettings
from ui.icons import icon
from ui.log_panel import LogPanel
from ui.theme import MARGIN_OUTER, SPACING_MIN, SPACING_PREFERRED


class ConnectWorker(QThread):
    """Runs the (blocking) SQL Server connection attempt off the UI thread."""

    finished_connect = Signal(bool, str)

    def __init__(self, connection: SqlServerConnection, config: ConnectionConfig, parent=None):
        super().__init__(parent)
        self._connection = connection
        self._config = config

    def run(self) -> None:
        try:
            self._connection.connect(self._config)
            self.finished_connect.emit(True, "")
        except ConnectionError_ as exc:
            self.finished_connect.emit(False, str(exc))


class RefreshDatabasesWorker(QThread):
    """Fetches the database list (with size/recovery model) off the UI thread."""

    finished_refresh = Signal(bool, list, str)

    def __init__(self, connection: SqlServerConnection, exclude_system: bool, parent=None):
        super().__init__(parent)
        self._connection = connection
        self._exclude_system = exclude_system

    def run(self) -> None:
        try:
            databases = self._connection.list_databases(exclude_system=self._exclude_system)
            self.finished_refresh.emit(True, databases, "")
        except ConnectionError_ as exc:
            self.finished_refresh.emit(False, [], str(exc))


def _parse_hhmmss(text: str) -> int:
    """Parse an "HH:MM:SS" string (as produced by the backup engine) back to seconds."""
    try:
        hours, minutes, seconds = (int(part) for part in text.split(":"))
        return hours * 3600 + minutes * 60 + seconds
    except (ValueError, AttributeError):
        return 0


class BackupPage(QWidget):
    """Main backup workflow: connect, select databases, configure and run backups."""

    connection_state_changed = Signal(bool)
    operation_status_changed = Signal(str)
    current_database_changed = Signal(str)
    history_changed = Signal()
    notification_requested = Signal(str, str, str)  # title, message, kind

    def __init__(self, settings: AppSettings, history_store: BackupHistoryStore,
                 connection: SqlServerConnection, profile_store: ProfileStore, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._history_store = history_store
        self._profile_store = profile_store
        self._logger = get_logger()
        self.connection = connection

        self._connect_worker: Optional[ConnectWorker] = None
        self._refresh_worker: Optional[RefreshDatabasesWorker] = None
        self._backup_worker: Optional[BackupWorker] = None
        self._discovery_worker: Optional[DiscoveryWorker] = None
        self._databases: List[DatabaseInfo] = []

        self._is_connecting = False
        self._is_refreshing = False
        self._is_backing_up = False
        self._is_discovering = False

        # Run-time bookkeeping used only to derive the "Current Speed" /
        # "Current File Size" / "Estimated Finish" metrics in the UI; the
        # actual backup progress and file writing are entirely handled by
        # core.backup_engine and are unaffected by these estimates.
        self._backup_start_time = 0.0
        self._selected_size_by_db: Dict[str, float] = {}
        self._completed_size_mb = 0.0
        self._current_db_name = ""
        self._files_completed = 0
        self._files_total = 0

        self._build_ui()
        self._load_settings_into_ui()
        self._refresh_profile_combo()
        self._update_control_states()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)

        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER)
        content_layout.setSpacing(SPACING_MIN)

        content_layout.addWidget(self._build_connection_panel())
        content_layout.addWidget(self._build_database_panel())
        content_layout.addWidget(self._build_settings_panel())
        content_layout.addWidget(self._build_process_panel())

        self.log_panel = LogPanel(
            t("backup.card_log"),
            log_folder=self._settings.resolve_path(self._settings.get_section("logging").get("log_folder", "logs")),
        )
        content_layout.addWidget(self.log_panel)

    def _card(self, title: str) -> QGroupBox:
        box = QGroupBox(title)
        box.setObjectName("Card")
        return box

    def _build_connection_panel(self) -> QGroupBox:
        box = self._card(t("backup.card_connection"))
        outer = QVBoxLayout(box)
        outer.setSpacing(SPACING_MIN)

        # --- Server Profile Manager / Quick Connect row -----------------
        profile_row = QHBoxLayout()
        profile_row.setSpacing(6)
        self.profile_combo = QComboBox()
        self.profile_combo.setToolTip(t("backup.profile_combo_tooltip"))
        self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
        profile_row.addWidget(self.profile_combo, 1)

        def _small_button(icon_name: str, tooltip: str) -> QPushButton:
            btn = QPushButton(icon(icon_name), "")
            btn.setObjectName("IconButton")
            btn.setToolTip(tooltip)
            btn.setFixedWidth(34)
            return btn

        self.profile_new_button = _small_button("new", t("backup.profile_new_tooltip"))
        self.profile_save_button = _small_button("save", t("backup.profile_save_tooltip"))
        self.profile_update_button = _small_button("save", t("backup.profile_update_tooltip"))
        self.profile_rename_button = _small_button("rename", t("backup.profile_rename_tooltip"))
        self.profile_delete_button = _small_button("delete", t("backup.profile_delete_tooltip"))
        self.profile_duplicate_button = _small_button("duplicate", t("backup.profile_duplicate_tooltip"))
        self.profile_import_button = _small_button("import", t("backup.profile_import_tooltip"))
        self.profile_export_button = _small_button("export", t("backup.profile_export_tooltip"))

        self.profile_new_button.clicked.connect(self._on_profile_new)
        self.profile_save_button.clicked.connect(self._on_profile_save)
        self.profile_update_button.clicked.connect(self._on_profile_update)
        self.profile_rename_button.clicked.connect(self._on_profile_rename)
        self.profile_delete_button.clicked.connect(self._on_profile_delete)
        self.profile_duplicate_button.clicked.connect(self._on_profile_duplicate)
        self.profile_import_button.clicked.connect(self._on_profile_import)
        self.profile_export_button.clicked.connect(self._on_profile_export)

        for btn in (self.profile_new_button, self.profile_save_button, self.profile_update_button,
                    self.profile_rename_button, self.profile_delete_button, self.profile_duplicate_button,
                    self.profile_import_button, self.profile_export_button):
            profile_row.addWidget(btn)

        self.find_servers_button = QPushButton(icon("network"), t("backup.find_servers_button"))
        self.find_servers_button.setToolTip(t("backup.find_servers_tooltip"))
        self.find_servers_button.clicked.connect(self._on_find_servers)
        profile_row.addWidget(self.find_servers_button)

        outer.addLayout(profile_row)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("VDivider")
        separator.setFixedHeight(1)
        outer.addWidget(separator)

        # --- Compact connection grid -------------------------------------
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING_PREFERRED)
        grid.setVerticalSpacing(SPACING_MIN)
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 3)

        self.server_edit = QLineEdit()
        self.server_edit.setPlaceholderText(t("backup.placeholder_server"))
        self.server_edit.setToolTip(t("backup.tooltip_server"))
        self.instance_edit = QLineEdit()
        self.instance_edit.setPlaceholderText(t("backup.placeholder_instance"))
        self.instance_edit.setToolTip(t("backup.tooltip_instance"))

        self.auth_windows_radio = QRadioButton(t("backup.auth_windows"))
        self.auth_windows_radio.setToolTip(t("backup.auth_windows_tooltip"))
        self.auth_sql_radio = QRadioButton(t("backup.auth_sql"))
        self.auth_sql_radio.setToolTip(t("backup.auth_sql_tooltip"))
        self.auth_windows_radio.setChecked(True)
        self.auth_windows_radio.toggled.connect(self._on_auth_type_toggled)

        self.username_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self.status_label = QLabel(t("backup.status_disconnected"))
        self.status_label.setObjectName("StatusDisconnected")

        self.connect_button = QPushButton(icon("connect"), t("backup.connect_button"))
        self.connect_button.setObjectName("PrimaryButton")
        self.connect_button.setMinimumWidth(160)
        self.connect_button.clicked.connect(self._on_connect_clicked)

        grid.addWidget(QLabel(t("backup.label_server")), 0, 0)
        grid.addWidget(self.server_edit, 0, 1)
        grid.addWidget(QLabel(t("backup.label_instance")), 0, 2)
        grid.addWidget(self.instance_edit, 0, 3)

        auth_row = QHBoxLayout()
        auth_row.setSpacing(SPACING_PREFERRED)
        auth_row.addWidget(self.auth_windows_radio)
        auth_row.addWidget(self.auth_sql_radio)
        auth_row.addStretch()
        grid.addLayout(auth_row, 1, 0, 1, 4)

        grid.addWidget(QLabel(t("backup.label_username")), 2, 0)
        grid.addWidget(self.username_edit, 2, 1)
        grid.addWidget(QLabel(t("backup.label_password")), 2, 2)
        grid.addWidget(self.password_edit, 2, 3)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(SPACING_PREFERRED)
        bottom_row.addWidget(self.status_label)
        bottom_row.addStretch()
        bottom_row.addWidget(self.connect_button)
        grid.addLayout(bottom_row, 3, 0, 1, 4)

        outer.addLayout(grid)

        self._on_auth_type_toggled()
        return box

    def _build_database_panel(self) -> QGroupBox:
        box = self._card(t("backup.card_databases"))
        layout = QVBoxLayout(box)
        layout.setSpacing(SPACING_MIN)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.select_all_button = QPushButton(icon("select_all"), t("backup.select_all"))
        self.unselect_all_button = QPushButton(icon("unselect_all"), t("backup.unselect_all"))
        self.refresh_button = QPushButton(icon("refresh"), t("backup.refresh"))
        self.refresh_button.setToolTip(t("backup.refresh_tooltip"))
        self.exclude_system_checkbox = QCheckBox(t("backup.exclude_system"))

        self.select_all_button.clicked.connect(self._on_select_all)
        self.unselect_all_button.clicked.connect(self._on_unselect_all)
        self.refresh_button.clicked.connect(self._on_refresh_databases)
        self.exclude_system_checkbox.toggled.connect(self._on_refresh_databases)

        toolbar.addWidget(self.select_all_button)
        toolbar.addWidget(self.unselect_all_button)
        toolbar.addWidget(self.refresh_button)
        toolbar.addStretch()
        toolbar.addWidget(self.exclude_system_checkbox)
        layout.addLayout(toolbar)

        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        self.database_search_edit = QLineEdit()
        self.database_search_edit.setPlaceholderText(t("backup.search_placeholder"))
        self.database_search_edit.textChanged.connect(self._apply_database_filter)
        search_icon_label = QLabel()
        search_icon_label.setPixmap(icon("search").pixmap(16, 16))
        search_row.addWidget(search_icon_label)
        search_row.addWidget(self.database_search_edit, 1)

        filter_icon_label = QLabel()
        filter_icon_label.setPixmap(icon("filter").pixmap(16, 16))
        search_row.addWidget(filter_icon_label)
        self.database_filter_combo = QComboBox()
        for key, label in (
            ("all", t("backup.filter_all")), ("user", t("backup.filter_user")),
            ("system", t("backup.filter_system")), ("online", t("backup.filter_online")),
            ("offline", t("backup.filter_offline")),
        ):
            self.database_filter_combo.addItem(label, key)
        self.database_filter_combo.currentIndexChanged.connect(self._apply_database_filter)
        search_row.addWidget(self.database_filter_combo)
        layout.addLayout(search_row)

        self.database_table = QTableWidget(0, 6)
        self.database_table.setHorizontalHeaderLabels([
            t("backup.col_database"), t("backup.col_size"), t("backup.col_recovery_model"),
            t("backup.col_owner"), t("backup.col_status"), t("backup.col_last_backup"),
        ])
        header = self.database_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(90)
        self.database_table.setColumnWidth(1, 90)
        self.database_table.setColumnWidth(2, 130)
        self.database_table.setColumnWidth(3, 110)
        self.database_table.setColumnWidth(4, 90)
        self.database_table.setColumnWidth(5, 140)
        self.database_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.database_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.database_table.setAlternatingRowColors(True)
        self.database_table.setSortingEnabled(True)
        self.database_table.verticalHeader().setVisible(False)
        self.database_table.setMinimumHeight(280)
        self.database_table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.database_table.setToolTip(t("backup.table_tooltip"))
        self.database_table.cellDoubleClicked.connect(self._on_database_details)
        layout.addWidget(self.database_table)

        return box

    def _build_settings_panel(self) -> QGroupBox:
        box = self._card(t("backup.card_settings"))
        columns = QHBoxLayout()
        columns.setSpacing(SPACING_PREFERRED * 2)
        box_layout = QVBoxLayout(box)
        box_layout.addLayout(columns)

        # Left column: destination + naming pattern
        left = QVBoxLayout()
        left.setSpacing(SPACING_MIN)

        dest_label = QLabel(t("backup.destination_label"))
        dest_label.setProperty("role", "section")
        left.addWidget(dest_label)
        dest_row = QHBoxLayout()
        self.destination_edit = QLineEdit()
        self.destination_edit.setToolTip(t("backup.destination_tooltip"))
        self.browse_button = QPushButton(icon("folder"), t("backup.browse_button"))
        self.browse_button.clicked.connect(self._on_browse_destination)
        dest_row.addWidget(self.destination_edit, 1)
        dest_row.addWidget(self.browse_button)
        left.addLayout(dest_row)

        left.addSpacing(SPACING_MIN)

        pattern_label = QLabel(t("backup.pattern_label"))
        pattern_label.setProperty("role", "section")
        left.addWidget(pattern_label)
        self.name_pattern_edit = QLineEdit()
        self.name_pattern_edit.setToolTip(t("backup.pattern_tooltip"))
        left.addWidget(self.name_pattern_edit)
        hint = QLabel(t("backup.pattern_hint"))
        hint.setProperty("role", "muted")
        left.addWidget(hint)
        left.addStretch()

        # Right column: options
        right = QVBoxLayout()
        right.setSpacing(10)
        options_label = QLabel(t("backup.options_label"))
        options_label.setProperty("role", "section")
        right.addWidget(options_label)

        self.compression_checkbox = QCheckBox(t("backup.opt_compression"))
        self.compression_checkbox.setToolTip(t("backup.opt_compression_tooltip"))
        self.verify_checkbox = QCheckBox(t("backup.opt_verify"))
        self.verify_checkbox.setToolTip(t("backup.opt_verify_tooltip"))
        self.overwrite_checkbox = QCheckBox(t("backup.opt_overwrite"))
        self.overwrite_checkbox.setToolTip(t("backup.opt_overwrite_tooltip"))
        self.auto_create_checkbox = QCheckBox(t("backup.opt_auto_folder"))
        self.auto_create_checkbox.setToolTip(t("backup.opt_auto_folder_tooltip"))
        self.create_zip_checkbox = QCheckBox(t("backup.opt_create_zip"))
        self.create_zip_checkbox.setToolTip(t("backup.opt_create_zip_tooltip"))
        self.encrypt_zip_checkbox = QCheckBox(t("backup.opt_encrypt_zip"))
        self.encrypt_zip_checkbox.setToolTip(t("backup.opt_encrypt_zip_tooltip"))

        for cb in (self.compression_checkbox, self.verify_checkbox, self.overwrite_checkbox,
                   self.auto_create_checkbox, self.create_zip_checkbox, self.encrypt_zip_checkbox):
            right.addWidget(cb)

        self.zip_password_edit = QLineEdit()
        self.zip_password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.zip_password_edit.setPlaceholderText(t("backup.zip_password_placeholder"))
        right.addWidget(self.zip_password_edit)
        right.addStretch()

        self.create_zip_checkbox.toggled.connect(self._on_create_zip_toggled)
        self.encrypt_zip_checkbox.toggled.connect(self._on_create_zip_toggled)

        columns.addLayout(left, 1)
        columns.addLayout(right, 1)

        self._on_create_zip_toggled()
        return box

    def _metric(self, label_text: str) -> tuple:
        """Build a small (label-on-top, value-below) metric block for the progress grid."""
        container = QVBoxLayout()
        container.setSpacing(2)
        label = QLabel(label_text)
        label.setProperty("role", "metricLabel")
        value = QLabel(t("backup.value_placeholder"))
        value.setProperty("role", "metricValue")
        container.addWidget(label)
        container.addWidget(value)
        return container, value

    def _build_process_panel(self) -> QGroupBox:
        box = self._card(t("backup.card_process"))
        layout = QVBoxLayout(box)
        layout.setSpacing(SPACING_PREFERRED)

        button_row = QHBoxLayout()
        button_row.setSpacing(SPACING_MIN)
        self.start_backup_button = QPushButton(icon("backup"), t("backup.start_button"))
        self.start_backup_button.setObjectName("PrimaryButton")
        self.start_backup_button.setToolTip(t("backup.start_tooltip"))
        self.start_backup_button.clicked.connect(self._on_start_backup)
        self.cancel_backup_button = QPushButton(icon("cancel"), t("backup.cancel_button"))
        self.cancel_backup_button.setObjectName("DangerButton")
        self.cancel_backup_button.clicked.connect(self._on_cancel_backup)
        self.cancel_backup_button.setEnabled(False)
        button_row.addWidget(self.start_backup_button)
        button_row.addWidget(self.cancel_backup_button)
        button_row.addStretch()
        self.status_text_label = QLabel(t("backup.status_idle"))
        self.status_text_label.setProperty("role", "section")
        button_row.addWidget(self.status_text_label)
        layout.addLayout(button_row)

        layout.addWidget(self._progress_label(t("backup.progress_current_db")))
        self.current_progress_bar = QProgressBar()
        layout.addWidget(self.current_progress_bar)

        layout.addWidget(self._progress_label(t("backup.progress_current_file")))
        self.current_file_progress_bar = QProgressBar()
        layout.addWidget(self.current_file_progress_bar)

        layout.addWidget(self._progress_label(t("backup.progress_overall")))
        self.overall_progress_bar = QProgressBar()
        self.overall_progress_bar.setObjectName("OverallProgress")
        layout.addWidget(self.overall_progress_bar)

        metrics_grid = QGridLayout()
        metrics_grid.setHorizontalSpacing(SPACING_PREFERRED * 2)
        metrics_grid.setVerticalSpacing(SPACING_MIN)
        col1, self.elapsed_value = self._metric(t("backup.metric_elapsed"))
        col2, self.remaining_value = self._metric(t("backup.metric_remaining"))
        col3, self.speed_value = self._metric(t("backup.metric_speed"))
        col4, self.current_db_value = self._metric(t("backup.metric_current_db"))
        col5, self.current_file_size_value = self._metric(t("backup.metric_current_file_size"))
        col6, self.eta_value = self._metric(t("backup.metric_eta"))
        col7, self.files_completed_value = self._metric(t("backup.metric_files_completed"))
        col8, self.files_remaining_value = self._metric(t("backup.metric_files_remaining"))
        for idx, col in enumerate((col1, col2, col3, col4, col5, col6, col7, col8)):
            metrics_grid.addLayout(col, idx // 4, idx % 4)
        layout.addLayout(metrics_grid)

        return box

    @staticmethod
    def _progress_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "muted")
        return label

    # ------------------------------------------------------------------
    # Settings <-> UI
    # ------------------------------------------------------------------
    def _load_settings_into_ui(self) -> None:
        conn = self._settings.get_section("connection")
        self.server_edit.setText(conn.get("server", "localhost"))
        self.instance_edit.setText(conn.get("instance", ""))
        if conn.get("auth_type", "windows") == "sql":
            self.auth_sql_radio.setChecked(True)
        else:
            self.auth_windows_radio.setChecked(True)
        self.username_edit.setText(conn.get("username", ""))
        if conn.get("remember_credentials"):
            self.password_edit.setText(self._settings.get_encrypted_password())

        backup = self._settings.get_section("backup")
        # Keep the raw (possibly relative) configured value here so a
        # relative default like "backups" stays portable; it is resolved
        # to an absolute path only at the moment a backup actually runs.
        self.destination_edit.setText(backup.get("destination_folder", "backups"))
        self.name_pattern_edit.setText(backup.get("name_pattern", "{database}_{date}_{time}.bak"))
        self.compression_checkbox.setChecked(backup.get("compression", True))
        self.verify_checkbox.setChecked(backup.get("verify_backup", True))
        self.overwrite_checkbox.setChecked(backup.get("overwrite_existing", False))
        self.auto_create_checkbox.setChecked(backup.get("auto_create_folder", True))
        self.create_zip_checkbox.setChecked(backup.get("create_zip", False))
        self.encrypt_zip_checkbox.setChecked(backup.get("encrypt_zip", False))
        self.exclude_system_checkbox.setChecked(backup.get("exclude_system_databases", True))

    def _persist_backup_settings(self) -> None:
        self._settings.set_section("backup", {
            "destination_folder": self.destination_edit.text().strip(),
            "name_pattern": self.name_pattern_edit.text().strip(),
            "compression": self.compression_checkbox.isChecked(),
            "verify_backup": self.verify_checkbox.isChecked(),
            "overwrite_existing": self.overwrite_checkbox.isChecked(),
            "auto_create_folder": self.auto_create_checkbox.isChecked(),
            "create_zip": self.create_zip_checkbox.isChecked(),
            "encrypt_zip": self.encrypt_zip_checkbox.isChecked(),
            "exclude_system_databases": self.exclude_system_checkbox.isChecked(),
        })
        self._settings.set_section("connection", {
            "server": self.server_edit.text().strip(),
            "instance": self.instance_edit.text().strip(),
            "auth_type": "sql" if self.auth_sql_radio.isChecked() else "windows",
            "username": self.username_edit.text().strip(),
        })
        self._settings.save()

    # ------------------------------------------------------------------
    # Server Profile Manager
    # ------------------------------------------------------------------
    def _refresh_profile_combo(self, select_id: Optional[str] = None) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem(t("backup.profile_placeholder"), "")
        selected_index = 0
        for i, profile in enumerate(self._profile_store.get_all(), start=1):
            self.profile_combo.addItem(profile.display_name, profile.profile_id)
            if select_id and profile.profile_id == select_id:
                selected_index = i
        self.profile_combo.setCurrentIndex(selected_index)
        self.profile_combo.blockSignals(False)
        self._update_profile_button_states()

    def _current_profile_id(self) -> Optional[str]:
        data = self.profile_combo.currentData()
        return data or None

    def _update_profile_button_states(self) -> None:
        has_selection = self._current_profile_id() is not None
        self.profile_update_button.setEnabled(has_selection)
        self.profile_rename_button.setEnabled(has_selection)
        self.profile_delete_button.setEnabled(has_selection)
        self.profile_duplicate_button.setEnabled(has_selection)

    def _on_profile_selected(self, _index: int) -> None:
        self._update_profile_button_states()
        profile_id = self._current_profile_id()
        if not profile_id:
            return
        profile = self._profile_store.get(profile_id)
        if profile:
            self._fill_fields_from_profile(profile)

    def _fill_fields_from_profile(self, profile: ServerProfile) -> None:
        self.server_edit.setText(profile.server)
        self.instance_edit.setText(profile.instance)
        if profile.auth_type == "sql":
            self.auth_sql_radio.setChecked(True)
        else:
            self.auth_windows_radio.setChecked(True)
        self.username_edit.setText(profile.username)
        self.password_edit.setText(self._profile_store.get_password(profile))
        if profile.default_backup_folder:
            self.destination_edit.setText(profile.default_backup_folder)
        self._append_log("INFO", t("backup.log_profile_loaded", name=profile.display_name))

    def _profile_from_fields(self, display_name: str, profile_id: Optional[str] = None) -> ServerProfile:
        profile = ServerProfile(
            display_name=display_name,
            server=self.server_edit.text().strip(),
            instance=self.instance_edit.text().strip(),
            auth_type="sql" if self.auth_sql_radio.isChecked() else "windows",
            username=self.username_edit.text().strip(),
            default_backup_folder=self.destination_edit.text().strip(),
        )
        if profile_id:
            profile.profile_id = profile_id
        self._profile_store.set_password(profile, self.password_edit.text())
        return profile

    def _profile_name_taken(self, name: str, exclude_id: Optional[str] = None) -> bool:
        """Case-insensitive duplicate-name check, excluding the profile being edited."""
        name_lower = name.strip().lower()
        return any(
            p.display_name.strip().lower() == name_lower and p.profile_id != exclude_id
            for p in self._profile_store.get_all()
        )

    def _on_profile_new(self) -> None:
        name, ok = QInputDialog.getText(self, t("messages.new_profile_title"), t("messages.new_profile_label"))
        if not ok:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, t("messages.profile_name_empty_title"), t("messages.profile_name_empty_body"))
            return
        if self._profile_name_taken(name):
            QMessageBox.warning(self, t("messages.profile_name_exists_title"),
                                 t("messages.profile_name_exists_body", name=name))
            return
        profile = self._profile_from_fields(name)
        self._profile_store.save(profile)
        self._refresh_profile_combo(select_id=profile.profile_id)
        self._append_log("INFO", t("backup.log_profile_saved_new", name=profile.display_name))

    def _on_profile_save(self) -> None:
        profile_id = self._current_profile_id()
        if profile_id:
            self._on_profile_update()
        else:
            self._on_profile_new()

    def _on_profile_update(self) -> None:
        profile_id = self._current_profile_id()
        if not profile_id:
            return
        existing = self._profile_store.get(profile_id)
        display_name = existing.display_name if existing else "Profile"
        profile = self._profile_from_fields(display_name, profile_id=profile_id)
        self._profile_store.save(profile)
        self._refresh_profile_combo(select_id=profile_id)
        self._append_log("INFO", t("backup.log_profile_updated", name=display_name))

    def _on_profile_rename(self) -> None:
        profile_id = self._current_profile_id()
        if not profile_id:
            return
        profile = self._profile_store.get(profile_id)
        if not profile:
            return
        new_name, ok = QInputDialog.getText(
            self, t("messages.rename_profile_title"), t("messages.rename_profile_label"), text=profile.display_name
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name:
            QMessageBox.warning(self, t("messages.profile_name_empty_title"), t("messages.profile_name_empty_body"))
            return
        if new_name != profile.display_name and self._profile_name_taken(new_name, exclude_id=profile_id):
            QMessageBox.warning(self, t("messages.profile_name_exists_title"),
                                 t("messages.profile_name_exists_body", name=new_name))
            return
        old_name = profile.display_name
        profile.display_name = new_name
        self._profile_store.save(profile)
        self._refresh_profile_combo(select_id=profile_id)
        self._append_log("INFO", t("backup.log_profile_renamed", old_name=old_name, new_name=new_name))

    def _on_profile_delete(self) -> None:
        profile_id = self._current_profile_id()
        if not profile_id:
            return
        profile = self._profile_store.get(profile_id)
        name = profile.display_name if profile else ""
        confirm = QMessageBox.question(self, t("messages.delete_profile_title"),
                                        t("messages.delete_profile_body", name=name))
        if confirm == QMessageBox.StandardButton.Yes:
            self._profile_store.delete(profile_id)
            self._refresh_profile_combo()
            self._append_log("INFO", t("backup.log_profile_deleted", name=name))

    def _on_profile_duplicate(self) -> None:
        profile_id = self._current_profile_id()
        if not profile_id:
            return
        duplicate = self._profile_store.duplicate(profile_id)
        if duplicate:
            self._refresh_profile_combo(select_id=duplicate.profile_id)
            self._append_log("INFO", t("backup.log_profile_duplicated", name=duplicate.display_name))

    def _on_profile_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, t("messages.import_title"), "", "JSON Files (*.json)")
        if not path:
            return
        try:
            count = self._profile_store.import_from_file(path)
            self._refresh_profile_combo()
            QMessageBox.information(self, t("messages.import_complete_title"),
                                     t("messages.import_complete_body", count=count))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, t("messages.import_failed_title"),
                                 t("messages.import_failed_body", error=exc))

    def _on_profile_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, t("messages.export_title"), "server_profiles.json", "JSON Files (*.json)")
        if not path:
            return
        try:
            count = self._profile_store.export_to_file(path)
            QMessageBox.information(self, t("messages.export_complete_title"),
                                     t("messages.export_complete_body", count=count, path=path))
        except OSError as exc:
            QMessageBox.warning(self, t("messages.export_failed_title"),
                                 t("messages.export_failed_body", error=exc))

    # ------------------------------------------------------------------
    # SQL Server discovery
    # ------------------------------------------------------------------
    def _on_find_servers(self) -> None:
        if self._is_discovering:
            return
        self._is_discovering = True
        self.find_servers_button.setEnabled(False)
        self.find_servers_button.setText(t("backup.find_servers_searching"))
        self._append_log("INFO", t("backup.log_searching_servers"))

        self._discovery_worker = DiscoveryWorker(timeout=2.5)
        self._discovery_worker.finished_discovery.connect(self._on_discovery_finished)
        self._discovery_worker.start()

    def _on_discovery_finished(self, servers: List[DiscoveredServer]) -> None:
        self._is_discovering = False
        self.find_servers_button.setEnabled(True)
        self.find_servers_button.setText(t("backup.find_servers_button"))

        if not servers:
            QMessageBox.information(self, t("messages.no_servers_title"), t("messages.no_servers_body"))
            return

        names = [s.full_name for s in servers]
        choice, ok = QInputDialog.getItem(self, t("messages.servers_found_title"),
                                           t("messages.servers_found_label"), names, 0, False)
        if ok and choice:
            if "\\" in choice:
                server_part, instance_part = choice.split("\\", 1)
            else:
                server_part, instance_part = choice, ""
            self.server_edit.setText(server_part)
            self.instance_edit.setText(instance_part)
            self._append_log("INFO", t("backup.log_server_selected", name=choice))

    # ------------------------------------------------------------------
    # Connection handling
    # ------------------------------------------------------------------
    def _on_auth_type_toggled(self) -> None:
        is_sql = self.auth_sql_radio.isChecked()
        self.username_edit.setEnabled(is_sql)
        self.password_edit.setEnabled(is_sql)

    def _on_connect_clicked(self) -> None:
        if self._is_connecting or self._is_backing_up:
            return

        server = self.server_edit.text().strip()
        if not server:
            QMessageBox.warning(self, t("messages.missing_server_title"), t("messages.missing_server_body"))
            return

        if self.auth_sql_radio.isChecked() and not self.username_edit.text().strip():
            QMessageBox.warning(self, t("messages.missing_username_title"), t("messages.missing_username_body"))
            return

        config = ConnectionConfig(
            server=server,
            instance=self.instance_edit.text().strip(),
            auth_type="sql" if self.auth_sql_radio.isChecked() else "windows",
            username=self.username_edit.text().strip(),
            password=self.password_edit.text(),
        )

        self._is_connecting = True
        self.connect_button.setText(t("backup.connecting_button"))
        self._update_control_states()
        self.operation_status_changed.emit(t("backup.op_connecting"))

        self._connect_worker = ConnectWorker(self.connection, config)
        self._connect_worker.finished_connect.connect(self._on_connect_finished)
        self._connect_worker.start()

    def _on_connect_finished(self, success: bool, error_message: str) -> None:
        self._is_connecting = False
        self.connect_button.setText(t("backup.connect_button"))
        self._update_control_states()

        if success:
            driver = self.connection.driver_name or t("backup.unknown")
            self.status_label.setText(t("main.status_connected", server=self.connection.config.full_server))
            self._set_status_style(connected=True)
            self._append_log("INFO", t("backup.log_connected", server=self.connection.config.full_server, driver=driver))
            self._persist_backup_settings()
            self.connection_state_changed.emit(True)
            self.operation_status_changed.emit(t("backup.op_connected"))
            self._on_refresh_databases()
        else:
            self.status_label.setText(t("backup.status_disconnected"))
            self._set_status_style(connected=False)
            self._append_log("ERROR", error_message)
            self.connection_state_changed.emit(False)
            self.operation_status_changed.emit(t("backup.op_connection_failed"))
            self.notification_requested.emit(t("messages.notify_connection_failed_title"), error_message, "error")
            QMessageBox.critical(self, t("messages.connection_failed_title"), error_message)

    def _set_status_style(self, connected: bool) -> None:
        self.status_label.setObjectName("StatusConnected" if connected else "StatusDisconnected")
        style = self.status_label.style()
        style.unpolish(self.status_label)
        style.polish(self.status_label)

    # ------------------------------------------------------------------
    # Database list handling
    # ------------------------------------------------------------------
    def _on_refresh_databases(self) -> None:
        if self._is_refreshing or self._is_connecting or self._is_backing_up:
            return
        if not self.connection.is_connected:
            return
        self._is_refreshing = True
        self._update_control_states()
        self._refresh_worker = RefreshDatabasesWorker(
            self.connection, self.exclude_system_checkbox.isChecked()
        )
        self._refresh_worker.finished_refresh.connect(self._on_refresh_finished)
        self._refresh_worker.start()

    def _last_backup_map(self) -> Dict[str, str]:
        """Most recent successful backup timestamp per database name."""
        latest: Dict[str, str] = {}
        for record in self._history_store.get_all():
            if record.get("status") != "SUCCESS":
                continue
            name = record.get("database", "")
            stamp = f"{record.get('date', '')} {record.get('time', '')}".strip()
            if name and name not in latest:
                latest[name] = stamp  # get_all() is already sorted newest-first
        return latest

    def _on_refresh_finished(self, success: bool, databases: List[DatabaseInfo], error_message: str) -> None:
        self._is_refreshing = False
        self._update_control_states()
        if not success:
            self._append_log("ERROR", t("backup.log_refresh_failed", error=error_message))
            QMessageBox.critical(self, t("messages.refresh_failed_title"), error_message)
            return

        self._databases = databases
        last_backups = self._last_backup_map()
        never_text = t("backup.never")
        self.database_table.setSortingEnabled(False)
        self.database_table.setRowCount(len(databases))
        for row, db in enumerate(databases):
            checkbox_item = QTableWidgetItem(icon("database"), db.name)
            checkbox_item.setFlags(checkbox_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            checkbox_item.setCheckState(Qt.CheckState.Unchecked)
            self.database_table.setItem(row, 0, checkbox_item)
            self.database_table.setItem(row, 1, QTableWidgetItem(f"{db.size_mb:.2f}"))
            self.database_table.setItem(row, 2, QTableWidgetItem(db.recovery_model))
            self.database_table.setItem(row, 3, QTableWidgetItem(db.owner))
            self.database_table.setItem(row, 4, QTableWidgetItem(db.status))
            self.database_table.setItem(row, 5, QTableWidgetItem(last_backups.get(db.name, never_text)))
        self.database_table.setSortingEnabled(True)
        self._apply_database_filter()

        self._append_log("INFO", t("backup.log_databases_loaded", count=len(databases)))

    def _apply_database_filter(self) -> None:
        search_text = self.database_search_edit.text().strip().lower()
        filter_choice = self.database_filter_combo.currentData()

        for row in range(self.database_table.rowCount()):
            name_item = self.database_table.item(row, 0)
            status_item = self.database_table.item(row, 4)
            if name_item is None:
                continue
            name = name_item.text()
            db = next((d for d in self._databases if d.name == name), None)

            visible = True
            if search_text and search_text not in name.lower():
                visible = False
            if visible and db is not None:
                if filter_choice == "user" and db.is_system:
                    visible = False
                elif filter_choice == "system" and not db.is_system:
                    visible = False
                elif filter_choice == "online" and status_item and status_item.text().upper() != "ONLINE":
                    visible = False
                elif filter_choice == "offline" and status_item and status_item.text().upper() == "ONLINE":
                    visible = False

            self.database_table.setRowHidden(row, not visible)

    def _on_database_details(self, row: int, _column: int) -> None:
        name_item = self.database_table.item(row, 0)
        if name_item is None:
            return
        db = next((d for d in self._databases if d.name == name_item.text()), None)
        if db is None:
            return
        last_backup = self._last_backup_map().get(db.name, t("backup.never"))
        yes_no = t("backup.yes") if db.is_system else t("backup.no")
        QMessageBox.information(
            self, t("messages.database_details_title", name=db.name),
            f"{t('messages.database_details_database')}: {db.name}\n"
            f"{t('messages.database_details_size')}: {db.size_mb:.2f} MB\n"
            f"{t('messages.database_details_recovery_model')}: {db.recovery_model}\n"
            f"{t('messages.database_details_owner')}: {db.owner or t('backup.unknown')}\n"
            f"{t('messages.database_details_status')}: {db.status}\n"
            f"{t('messages.database_details_system')}: {yes_no}\n"
            f"{t('messages.database_details_last_backup')}: {last_backup}",
        )

    def _on_select_all(self) -> None:
        self._set_all_checked(True)

    def _on_unselect_all(self) -> None:
        self._set_all_checked(False)

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for row in range(self.database_table.rowCount()):
            if self.database_table.isRowHidden(row):
                continue
            item = self.database_table.item(row, 0)
            if item:
                item.setCheckState(state)

    def _selected_databases(self) -> List[str]:
        selected = []
        for row in range(self.database_table.rowCount()):
            item = self.database_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                selected.append(item.text())
        return selected

    # ------------------------------------------------------------------
    # Backup settings handlers
    # ------------------------------------------------------------------
    def _on_browse_destination(self) -> None:
        start_dir = self._settings.resolve_path(self.destination_edit.text().strip() or "backups")
        folder = QFileDialog.getExistingDirectory(self, t("settings.select_folder_title"), start_dir)
        if folder:
            self.destination_edit.setText(folder)

    def _on_create_zip_toggled(self) -> None:
        zip_enabled = self.create_zip_checkbox.isChecked()
        self.encrypt_zip_checkbox.setEnabled(zip_enabled)
        self.zip_password_edit.setEnabled(zip_enabled and self.encrypt_zip_checkbox.isChecked())

    # ------------------------------------------------------------------
    # Backup process
    # ------------------------------------------------------------------
    def trigger_start_backup(self) -> None:
        """Public entry point for the Ctrl+B keyboard shortcut."""
        self._on_start_backup()

    def trigger_refresh(self) -> None:
        """Public entry point for the F5 keyboard shortcut."""
        self._on_refresh_databases()

    def trigger_new_profile(self) -> None:
        """Public entry point for the Ctrl+N keyboard shortcut."""
        self._on_profile_new()

    def trigger_save_profile(self) -> None:
        """Public entry point for the Ctrl+S keyboard shortcut."""
        self._on_profile_save()

    def clear_log(self) -> None:
        """Public entry point for the Ctrl+L keyboard shortcut."""
        self.log_panel.clear_log()

    def _on_start_backup(self) -> None:
        if self._is_backing_up or self._is_connecting or self._is_refreshing:
            return

        if not self.connection.is_connected:
            QMessageBox.warning(self, t("messages.not_connected_title"), t("messages.not_connected_backup_body"))
            return

        databases = self._selected_databases()
        if not databases:
            QMessageBox.warning(self, t("messages.no_databases_title"), t("messages.no_databases_body"))
            return

        destination_raw = self.destination_edit.text().strip()
        if not destination_raw:
            QMessageBox.warning(self, t("messages.missing_destination_title"), t("messages.missing_destination_body"))
            return
        # Resolve relative to the application's base folder at the point of
        # use (not when displaying/persisting), so a relative "backups"
        # default keeps working if the portable app folder is moved.
        destination = self._settings.resolve_path(destination_raw)

        if self.encrypt_zip_checkbox.isChecked() and not self.zip_password_edit.text():
            QMessageBox.warning(self, t("messages.missing_zip_password_title"), t("messages.missing_zip_password_body"))
            return

        confirm = QMessageBox.question(
            self, t("messages.confirm_backup_title"),
            t("messages.confirm_backup_body", count=len(databases), destination=destination),
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self._persist_backup_settings()

        options = BackupOptions(
            destination_folder=destination,
            name_pattern=self.name_pattern_edit.text().strip() or "{database}_{date}_{time}.bak",
            compression=self.compression_checkbox.isChecked(),
            verify_backup=self.verify_checkbox.isChecked(),
            overwrite_existing=self.overwrite_checkbox.isChecked(),
            auto_create_folder=self.auto_create_checkbox.isChecked(),
            create_zip=self.create_zip_checkbox.isChecked(),
            encrypt_zip=self.encrypt_zip_checkbox.isChecked(),
            zip_password=self.zip_password_edit.text(),
        )

        self.log_panel.clear_log()
        self.overall_progress_bar.setValue(0)
        self.current_progress_bar.setValue(0)
        self.current_file_progress_bar.setValue(0)
        self._is_backing_up = True
        self._backup_start_time = time.monotonic()
        self._completed_size_mb = 0.0
        self._files_completed = 0
        self._files_total = len(databases)
        self._selected_size_by_db = {db.name: db.size_mb for db in self._databases if db.name in databases}
        self.files_completed_value.setText(f"0 / {self._files_total}")
        self.files_remaining_value.setText(str(self._files_total))
        self._update_control_states()
        self.operation_status_changed.emit(t("backup.op_backing_up"))

        self._backup_worker = BackupWorker(self.connection, databases, options)
        self._backup_worker.progress_overall.connect(self.overall_progress_bar.setValue)
        self._backup_worker.progress_current.connect(self._on_current_progress)
        self._backup_worker.database_started.connect(self._on_database_started)
        self._backup_worker.database_finished.connect(self._on_database_finished)
        self._backup_worker.log_message.connect(self._append_log)
        self._backup_worker.time_update.connect(self._on_time_update)
        self._backup_worker.all_finished.connect(self._on_all_finished)
        self._backup_worker.start()

    def _on_cancel_backup(self) -> None:
        if self._backup_worker is not None:
            self._backup_worker.request_cancel()
            self.cancel_backup_button.setEnabled(False)
            self.status_text_label.setText(t("backup.status_cancelling"))
            self.operation_status_changed.emit(t("backup.op_cancelling"))
            self._append_log("WARNING", t("backup.log_cancel_requested"))

    def _update_control_states(self) -> None:
        """Centralizes enable/disable of every control that could otherwise
        be used to start a second, overlapping operation (connect / refresh /
        backup) on the shared SQL Server connection."""
        busy = self._is_connecting or self._is_refreshing or self._is_backing_up
        connected = self.connection.is_connected

        self.connect_button.setEnabled(not busy)
        self.refresh_button.setEnabled(connected and not busy)
        self.select_all_button.setEnabled(not busy)
        self.unselect_all_button.setEnabled(not busy)
        self.exclude_system_checkbox.setEnabled(not busy)
        self.start_backup_button.setEnabled(connected and not busy)
        self.cancel_backup_button.setEnabled(self._is_backing_up)
        self.find_servers_button.setEnabled(not busy and not self._is_discovering)

    def _on_database_started(self, db_name: str) -> None:
        self._current_db_name = db_name
        self.status_text_label.setText(t("backup.status_backing_up", database=db_name))
        self.current_db_value.setText(db_name)
        self.current_database_changed.emit(db_name)
        self.current_progress_bar.setValue(0)
        self.current_file_progress_bar.setValue(0)
        self.current_file_size_value.setText("0.0 / %.1f MB" % self._selected_size_by_db.get(db_name, 0.0))

    def _on_current_progress(self, pct: int) -> None:
        self.current_progress_bar.setValue(pct)
        self.current_file_progress_bar.setValue(pct)
        db_size = self._selected_size_by_db.get(self._current_db_name, 0.0)
        done = db_size * pct / 100.0
        self.current_file_size_value.setText(f"{done:.1f} / {db_size:.1f} MB")
        self.operation_status_changed.emit(t("backup.op_backing_up_progress", database=self._current_db_name, percent=pct))

    def _on_database_finished(self, record_dict: dict) -> None:
        # Persist immediately so no record is lost; the History page reads
        # this store independently and is refreshed via history_changed.
        self._history_store.add_record(BackupHistoryRecord(**record_dict))
        if record_dict.get("status") == "SUCCESS":
            self._completed_size_mb += record_dict.get("size_mb", 0.0) or 0.0
        self._files_completed += 1
        self.files_completed_value.setText(f"{self._files_completed} / {self._files_total}")
        self.files_remaining_value.setText(str(max(0, self._files_total - self._files_completed)))
        self.history_changed.emit()

    def _on_time_update(self, elapsed: str, remaining: str) -> None:
        self.elapsed_value.setText(elapsed)
        self.remaining_value.setText(remaining)

        elapsed_seconds = _parse_hhmmss(elapsed)
        current_db_size = self._selected_size_by_db.get(self._current_db_name, 0.0)
        current_pct = self.current_progress_bar.value()
        done_mb = self._completed_size_mb + (current_db_size * current_pct / 100.0)

        if elapsed_seconds > 0 and done_mb > 0:
            speed = done_mb / elapsed_seconds
            self.speed_value.setText(f"{speed:.2f} MB/s")
        else:
            self.speed_value.setText(t("backup.value_placeholder"))

        remaining_seconds = _parse_hhmmss(remaining)
        if remaining_seconds > 0:
            finish_at = datetime.now() + timedelta(seconds=remaining_seconds)
            self.eta_value.setText(finish_at.strftime("%H:%M:%S"))
        else:
            self.eta_value.setText(t("backup.value_placeholder"))

    def _on_all_finished(self, success: bool, success_count: int, total: int) -> None:
        self._is_backing_up = False
        self._update_control_states()
        self.status_text_label.setText(t("backup.status_idle"))
        self.current_db_value.setText(t("backup.value_placeholder"))
        self.current_database_changed.emit("")

        total_size = self._completed_size_mb
        elapsed_seconds = _parse_hhmmss(self.elapsed_value.text())
        compression_note = ""
        if self.compression_checkbox.isChecked() and total_size > 0:
            selected_total_mb = sum(self._selected_size_by_db.values())
            if selected_total_mb > 0:
                ratio = (1 - (total_size / selected_total_mb)) * 100
                compression_note = t("backup.log_compression_note", percent=f"{ratio:.0f}")

        summary = t(
            "backup.log_backup_summary",
            success=success_count, total=total, size=f"{total_size:.1f}",
            seconds=elapsed_seconds, compression=compression_note,
        )
        self._append_log("INFO", summary)
        self.operation_status_changed.emit(t("backup.op_completed") if success else t("backup.op_completed_with_errors"))

        if success:
            self.notification_requested.emit(t("messages.notify_backup_completed_title"), summary, "success")
            QMessageBox.information(self, t("messages.backup_complete_title"), summary)
        else:
            self.notification_requested.emit(t("messages.notify_backup_issues_title"), summary, "warning")
            QMessageBox.warning(self, t("messages.backup_issues_title"), summary)

    def _append_log(self, level: str, message: str) -> None:
        self.log_panel.append_entry(level, message)
        getattr(self._logger, level.lower(), self._logger.info)(message)

    # ------------------------------------------------------------------
    # Application shutdown
    # ------------------------------------------------------------------
    def has_active_operation(self) -> bool:
        """True if a connect/refresh/backup worker thread is currently running."""
        return any(
            worker is not None and worker.isRunning()
            for worker in (self._connect_worker, self._refresh_worker, self._backup_worker)
        )

    def shutdown(self) -> None:
        """Best-effort cancel-and-wait for any running worker, called when the
        application is closing so no QThread is destroyed while still running."""
        if self._backup_worker is not None and self._backup_worker.isRunning():
            self._backup_worker.request_cancel()
            self._backup_worker.wait(5000)
        for worker in (self._connect_worker, self._refresh_worker, self._discovery_worker):
            if worker is not None and worker.isRunning():
                worker.wait(5000)
