"""
Main application window: a slim header (logo, title, connection LED,
Settings/About), the Backup / Restore / History tabbed workspace, a rich
status bar, global keyboard shortcuts, Windows notifications, and a
one-time startup diagnostics check.
"""

from __future__ import annotations

import getpass
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.connection import SqlServerConnection, get_available_driver
from core.history import BackupHistoryStore
from core.i18n import t
from core.logger import get_logger
from core.profiles import ProfileStore
from core.scheduler import SchedulerService
from core.settings import AppSettings, CredentialCipher
from ui.about_dialog import APP_NAME, APP_VERSION, COMPANY_NAME, AboutDialog
from ui.backup_page import BackupPage
from ui.history_page import HistoryPage
from ui.icons import icon
from ui.restore_page import RestorePage
from ui.settings_dialog import SettingsDialog
from ui.theme import MARGIN_OUTER
from ui.widgets import StatusLED

_TRAY_ICON_KIND_MAP = {
    "success": QSystemTrayIcon.MessageIcon.Information,
    "info": QSystemTrayIcon.MessageIcon.Information,
    "warning": QSystemTrayIcon.MessageIcon.Warning,
    "error": QSystemTrayIcon.MessageIcon.Critical,
}


class MainWindow(QMainWindow):
    """Top-level application window."""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._logger = get_logger()

        self.setWindowTitle(APP_NAME)
        self.resize(1366, 860)
        # 1366x768 is the smallest resolution this UI is designed and
        # verified against; enforcing it as the floor prevents the layout
        # from ever being squeezed into a size where controls would clip
        # or a horizontal scrollbar would appear.
        self.setMinimumSize(1366, 768)

        base_path = os.path.dirname(os.path.dirname(__file__))
        history_path = os.path.join(
            self._settings.resolve_path(self._settings.get_section("logging").get("log_folder", "logs")),
            "backup_history.json",
        )
        self.history_store = BackupHistoryStore(history_path)
        self.connection = SqlServerConnection()

        profiles_cipher = CredentialCipher(os.path.join(base_path, "config", "secret.key"))
        self.profile_store = ProfileStore(os.path.join(base_path, "config", "profiles.json"), profiles_cipher)

        self._build_ui()
        self._build_status_bar()
        self._build_tray_icon()
        self._build_shortcuts()

        self.scheduler = SchedulerService(self._settings, self.history_store, self)
        self.scheduler.start()

        self._run_startup_diagnostics()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_header())

        self.tabs = QTabWidget()

        self.backup_page = BackupPage(self._settings, self.history_store, self.connection, self.profile_store)
        self.restore_page = RestorePage(self.connection, self._settings)
        self.history_page = HistoryPage(self.history_store, self._settings)

        self.backup_page.connection_state_changed.connect(self._on_connection_state_changed)
        self.backup_page.operation_status_changed.connect(self._set_status_text)
        self.backup_page.current_database_changed.connect(self._on_current_database_changed)
        self.backup_page.history_changed.connect(self.history_page.refresh)
        self.backup_page.notification_requested.connect(self._show_notification)
        self.restore_page.operation_status_changed.connect(self._set_status_text)
        self.restore_page.notification_requested.connect(self._show_notification)

        self.tabs.addTab(self.backup_page, icon("backup"), t("main.tab_backup"))
        self.tabs.addTab(self.restore_page, icon("restore"), t("main.tab_restore"))
        self.tabs.addTab(self.history_page, icon("history"), t("main.tab_history"))

        root_layout.addWidget(self.tabs)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(48)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(MARGIN_OUTER, 0, MARGIN_OUTER, 0)
        layout.setSpacing(10)

        logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "logo.png")
        if os.path.exists(logo_path):
            logo_label = QLabel()
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                logo_label.setPixmap(pixmap.scaledToHeight(34, Qt.TransformationMode.SmoothTransformation))
                layout.addWidget(logo_label)

        title_label = QLabel(APP_NAME)
        title_label.setObjectName("HeaderTitleCompact")
        layout.addWidget(title_label)

        layout.addStretch()

        self.header_led = StatusLED()
        layout.addWidget(self.header_led)

        self.header_status_label = QLabel(t("main.status_disconnected"))
        self.header_status_label.setObjectName("StatusDisconnected")
        layout.addWidget(self.header_status_label)

        divider = QFrame()
        divider.setObjectName("VDivider")
        divider.setFixedWidth(1)
        divider.setFixedHeight(24)
        layout.addWidget(divider)

        settings_button = QPushButton(icon("settings"), t("main.settings_button"))
        settings_button.setObjectName("IconButton")
        settings_button.clicked.connect(self._on_open_settings)
        layout.addWidget(settings_button)

        about_button = QPushButton(icon("about"), t("main.about_button"))
        about_button.setObjectName("IconButton")
        about_button.clicked.connect(self._on_open_about)
        layout.addWidget(about_button)

        return header

    def _build_status_bar(self) -> None:
        bar = QStatusBar()
        self.setStatusBar(bar)

        self.status_primary_label = QLabel(t("main.statusbar_ready"))
        self.status_primary_label.setProperty("role", "statusPrimary")
        bar.addWidget(self.status_primary_label)

        self.status_current_db_label = QLabel("")
        bar.addWidget(self._status_separator())
        bar.addWidget(self.status_current_db_label)

        self.status_server_label = QLabel(t("main.statusbar_no_server"))
        bar.addPermanentWidget(self._status_separator())
        bar.addPermanentWidget(self.status_server_label)

        user_label = QLabel(t("main.statusbar_user", user=getpass.getuser()))
        bar.addPermanentWidget(self._status_separator())
        bar.addPermanentWidget(user_label)

        version_label = QLabel(f"v{APP_VERSION}")
        bar.addPermanentWidget(self._status_separator())
        bar.addPermanentWidget(version_label)

        company_label = QLabel(COMPANY_NAME)
        bar.addPermanentWidget(self._status_separator())
        bar.addPermanentWidget(company_label)

    @staticmethod
    def _status_separator() -> QFrame:
        sep = QFrame()
        sep.setObjectName("VDivider")
        sep.setFixedWidth(1)
        sep.setFixedHeight(14)
        return sep

    def _build_tray_icon(self) -> None:
        self.tray_icon = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "icon.ico")
        app_icon = QIcon(icon_path) if os.path.exists(icon_path) else self.windowIcon()
        self.tray_icon = QSystemTrayIcon(app_icon, self)
        self.tray_icon.setToolTip(APP_NAME)
        self.tray_icon.show()

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.backup_page.trigger_new_profile)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.backup_page.trigger_save_profile)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self.backup_page.trigger_start_backup)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.restore_page.trigger_start_restore)
        QShortcut(QKeySequence("F5"), self, activated=self.backup_page.trigger_refresh)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._on_clear_active_log)

    def _on_clear_active_log(self) -> None:
        current = self.tabs.currentWidget()
        if current is self.backup_page:
            self.backup_page.clear_log()
        elif current is self.restore_page:
            self.restore_page.clear_log()

    # ------------------------------------------------------------------
    # State updates
    # ------------------------------------------------------------------
    def _on_connection_state_changed(self, connected: bool) -> None:
        self.header_led.set_connected(connected)
        if connected and self.connection.config:
            self.header_status_label.setText(t("main.status_connected", server=self.connection.config.full_server))
            self.header_status_label.setObjectName("StatusConnected")
            self.status_server_label.setText(t("main.statusbar_server", server=self.connection.config.full_server))
        else:
            self.header_status_label.setText(t("main.status_disconnected"))
            self.header_status_label.setObjectName("StatusDisconnected")
            self.status_server_label.setText(t("main.statusbar_no_server"))
        style = self.header_status_label.style()
        style.unpolish(self.header_status_label)
        style.polish(self.header_status_label)

    def _on_current_database_changed(self, db_name: str) -> None:
        self.status_current_db_label.setText(t("main.statusbar_current_database", name=db_name) if db_name else "")

    def _set_status_text(self, text: str) -> None:
        self.status_primary_label.setText(text)

    def _show_notification(self, title: str, message: str, kind: str) -> None:
        if self.tray_icon is None:
            return
        message_icon = _TRAY_ICON_KIND_MAP.get(kind, QSystemTrayIcon.MessageIcon.Information)
        self.tray_icon.showMessage(title, message, message_icon, 5000)

    def _on_open_settings(self) -> None:
        dialog = SettingsDialog(self._settings, self)
        dialog.exec()

    def _on_open_about(self) -> None:
        dialog = AboutDialog(self)
        dialog.exec()

    # ------------------------------------------------------------------
    # Startup diagnostics
    # ------------------------------------------------------------------
    def _run_startup_diagnostics(self) -> None:
        """Best-effort environment checks, logged always and surfaced to the
        user only if something looks wrong (never blocks normal startup)."""
        issues = []

        if get_available_driver() is None:
            issues.append(t("main.diagnostics_driver_missing"))

        backup_folder = self._settings.resolve_path(
            self._settings.get_section("backup").get("destination_folder", "backups")
        )
        try:
            os.makedirs(backup_folder, exist_ok=True)
            probe_path = os.path.join(backup_folder, ".write_test")
            with open(probe_path, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe_path)
        except OSError as exc:
            issues.append(t("main.diagnostics_folder_not_writable", folder=backup_folder, error=exc))

        log_folder = self._settings.resolve_path(self._settings.get_section("logging").get("log_folder", "logs"))
        if not os.path.isdir(log_folder):
            issues.append(t("main.diagnostics_log_folder_missing", folder=log_folder))

        key_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "secret.key")
        if not os.path.exists(key_path):
            issues.append(t("main.diagnostics_key_missing"))

        try:
            self.history_store.get_all()
        except Exception as exc:  # pylint: disable=broad-except
            issues.append(t("main.diagnostics_history_missing", error=exc))

        try:
            self.profile_store.get_all()
        except Exception as exc:  # pylint: disable=broad-except
            issues.append(t("main.diagnostics_profiles_missing", error=exc))

        if issues:
            self._logger.warning("Startup diagnostics found %d issue(s): %s", len(issues), "; ".join(issues))
            QMessageBox.warning(
                self, t("main.diagnostics_title"),
                t("main.diagnostics_intro") + "\n\n" + "\n".join(f"- {issue}" for issue in issues),
            )
        else:
            self._logger.info("Startup diagnostics passed: ODBC driver, backup folder, log folder, history, and profiles all OK.")

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self.backup_page.has_active_operation() or self.restore_page.has_active_operation():
            confirm = QMessageBox.question(
                self, t("main.operation_in_progress_title"),
                t("main.operation_in_progress_body"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        try:
            # Best-effort: request cancellation and wait briefly for worker
            # threads to finish so no QThread is destroyed while still running.
            self.backup_page.shutdown()
            self.restore_page.shutdown()
            self.scheduler.stop()
            if self.connection.is_connected:
                self.connection.disconnect()
        except Exception as exc:  # pylint: disable=broad-except
            self._logger.error("Error during shutdown: %s", exc)
        finally:
            event.accept()
