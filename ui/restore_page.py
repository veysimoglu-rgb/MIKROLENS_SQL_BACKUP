"""
Restore page: browse a .bak file, preview its contents (database, backup
date/size, SQL Server version, estimated restore time), choose the target
database name, optionally overwrite an existing database, and run the
restore with live progress and logging. Uses the same SQL Server
connection established on the Backup page. Presentation only - the actual
restore is delegated unchanged to core.restore_engine.RestoreWorker; the
info preview uses the additive, read-only core.restore_engine.BackupInfoWorker.
All user-visible text is looked up through core.i18n.t().
"""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.connection import SqlServerConnection
from core.i18n import t
from core.logger import get_logger
from core.restore_engine import BackupInfoWorker, RestoreOptions, RestoreWorker
from ui.icons import icon
from ui.log_panel import LogPanel
from ui.theme import MARGIN_OUTER, SPACING_MIN, SPACING_PREFERRED


class RestorePage(QWidget):
    """Restore workflow UI: browse backup file, preview it, select target DB, run restore."""

    operation_status_changed = Signal(str)
    notification_requested = Signal(str, str, str)  # title, message, kind

    def __init__(self, connection: SqlServerConnection, settings, parent=None):
        super().__init__(parent)
        self.connection = connection
        self._settings = settings
        self._logger = get_logger()
        self._restore_worker: Optional[RestoreWorker] = None
        self._info_worker: Optional[BackupInfoWorker] = None
        self._is_restoring = False

        self._build_ui()

    def _card(self, title: str) -> QGroupBox:
        box = QGroupBox(title)
        box.setObjectName("Card")
        return box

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

        layout = QVBoxLayout(content)
        layout.setContentsMargins(MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER)
        layout.setSpacing(SPACING_MIN)

        layout.addWidget(self._build_source_panel())
        layout.addWidget(self._build_info_panel())
        layout.addWidget(self._build_process_panel())

        self.log_panel = LogPanel(
            t("restore.card_log"),
            log_folder=self._settings.resolve_path(self._settings.get_section("logging").get("log_folder", "logs")),
        )
        layout.addWidget(self.log_panel)

    def _build_source_panel(self) -> QGroupBox:
        box = self._card(t("restore.card_source"))
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(SPACING_PREFERRED)
        grid.setVerticalSpacing(SPACING_MIN)
        grid.setColumnStretch(1, 1)

        self.backup_file_edit = QLineEdit()
        self.backup_file_edit.setToolTip(t("restore.tooltip_backup_file"))
        self.browse_button = QPushButton(icon("folder"), t("restore.browse_button"))
        self.browse_button.clicked.connect(self._on_browse_backup)

        self.target_db_edit = QLineEdit()
        self.target_db_edit.setPlaceholderText(t("restore.placeholder_target_db"))

        self.overwrite_checkbox = QCheckBox(t("restore.overwrite"))
        self.overwrite_checkbox.setToolTip(t("restore.overwrite_tooltip"))

        grid.addWidget(QLabel(t("restore.label_backup_file")), 0, 0)
        grid.addWidget(self.backup_file_edit, 0, 1)
        grid.addWidget(self.browse_button, 0, 2)

        grid.addWidget(QLabel(t("restore.label_target_db")), 1, 0)
        grid.addWidget(self.target_db_edit, 1, 1)
        grid.addWidget(self.overwrite_checkbox, 1, 2)

        return box

    def _build_info_panel(self) -> QGroupBox:
        box = self._card(t("restore.card_info"))
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(SPACING_PREFERRED * 2)
        grid.setVerticalSpacing(SPACING_MIN)

        def _value_label() -> QLabel:
            value = QLabel(t("restore.value_placeholder"))
            value.setProperty("role", "metricValue")
            return value

        self.info_database_value = _value_label()
        self.info_date_value = _value_label()
        self.info_size_value = _value_label()
        self.info_version_value = _value_label()
        self.info_files_value = _value_label()
        self.info_eta_value = _value_label()

        pairs = [
            (t("restore.info_database"), self.info_database_value), (t("restore.info_date"), self.info_date_value),
            (t("restore.info_size"), self.info_size_value), (t("restore.info_version"), self.info_version_value),
            (t("restore.info_files"), self.info_files_value), (t("restore.info_eta"), self.info_eta_value),
        ]
        for idx, (label_text, value_widget) in enumerate(pairs):
            label = QLabel(label_text)
            label.setProperty("role", "metricLabel")
            col = idx % 3
            row = (idx // 3) * 2
            grid.addWidget(label, row, col)
            grid.addWidget(value_widget, row + 1, col)

        return box

    def _build_process_panel(self) -> QGroupBox:
        box = self._card(t("restore.card_process"))
        layout = QVBoxLayout(box)
        layout.setSpacing(SPACING_PREFERRED)

        button_row = QHBoxLayout()
        button_row.setSpacing(SPACING_MIN)
        self.start_restore_button = QPushButton(icon("restore"), t("restore.start_button"))
        self.start_restore_button.setObjectName("PrimaryButton")
        self.start_restore_button.setToolTip(t("restore.start_tooltip"))
        self.start_restore_button.clicked.connect(self._on_start_restore)
        self.cancel_restore_button = QPushButton(icon("cancel"), t("restore.cancel_button"))
        self.cancel_restore_button.setObjectName("DangerButton")
        self.cancel_restore_button.clicked.connect(self._on_cancel_restore)
        self.cancel_restore_button.setEnabled(False)
        button_row.addWidget(self.start_restore_button)
        button_row.addWidget(self.cancel_restore_button)
        button_row.addStretch()
        self.status_text_label = QLabel(t("restore.status_idle"))
        self.status_text_label.setProperty("role", "section")
        button_row.addWidget(self.status_text_label)
        layout.addLayout(button_row)

        progress_label = QLabel(t("restore.progress_label"))
        progress_label.setProperty("role", "muted")
        layout.addWidget(progress_label)
        self.progress_bar = QProgressBar()
        layout.addWidget(self.progress_bar)

        time_row = QHBoxLayout()
        time_row.setSpacing(SPACING_PREFERRED * 2)
        elapsed_col = QVBoxLayout()
        elapsed_label = QLabel(t("restore.metric_elapsed"))
        elapsed_label.setProperty("role", "metricLabel")
        self.elapsed_value = QLabel(t("restore.value_placeholder"))
        self.elapsed_value.setProperty("role", "metricValue")
        elapsed_col.addWidget(elapsed_label)
        elapsed_col.addWidget(self.elapsed_value)

        remaining_col = QVBoxLayout()
        remaining_label = QLabel(t("restore.metric_remaining"))
        remaining_label.setProperty("role", "metricLabel")
        self.remaining_value = QLabel(t("restore.value_placeholder"))
        self.remaining_value.setProperty("role", "metricValue")
        remaining_col.addWidget(remaining_label)
        remaining_col.addWidget(self.remaining_value)

        time_row.addLayout(elapsed_col)
        time_row.addLayout(remaining_col)
        time_row.addStretch()
        layout.addLayout(time_row)

        return box

    def _on_browse_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, t("restore.browse_button"), "", "SQL Backup Files (*.bak);;All Files (*)")
        if path:
            self.backup_file_edit.setText(path)
            if not self.target_db_edit.text().strip():
                base = os.path.splitext(os.path.basename(path))[0]
                self.target_db_edit.setText(base.split("_")[0])
            if self._settings.get_section("restore").get("show_info_preview", True):
                self._load_backup_info(path)

    def _load_backup_info(self, path: str) -> None:
        if not self.connection.is_connected:
            return
        self._reset_info_panel()
        self._info_worker = BackupInfoWorker(self.connection, path)
        self._info_worker.finished_info.connect(self._on_backup_info_finished)
        self._info_worker.start()

    def _reset_info_panel(self) -> None:
        for widget in (self.info_database_value, self.info_date_value, self.info_size_value,
                       self.info_version_value, self.info_files_value, self.info_eta_value):
            widget.setText(t("restore.loading"))

    def _on_backup_info_finished(self, success: bool, info, error_message: str) -> None:
        if not success or info is None:
            for widget in (self.info_database_value, self.info_date_value, self.info_size_value,
                           self.info_version_value, self.info_files_value, self.info_eta_value):
                widget.setText(t("restore.value_placeholder"))
            if error_message:
                self._append_log("WARNING", t("restore.log_info_failed", error=error_message))
            return

        self.info_database_value.setText(info.database_name)
        self.info_date_value.setText(info.backup_start.split(".")[0] if info.backup_start else t("restore.value_placeholder"))
        compressed_suffix = t("restore.size_compressed_suffix") if info.is_compressed else ""
        self.info_size_value.setText(f"{info.backup_size_mb:.1f} MB{compressed_suffix}")
        self.info_version_value.setText(info.sql_server_version)
        self.info_files_value.setText(str(info.file_count))
        minutes, seconds = divmod(int(info.estimated_restore_seconds), 60)
        self.info_eta_value.setText(
            t("restore.eta_format", minutes=minutes, seconds=seconds)
            if info.estimated_restore_seconds > 0 else t("restore.value_placeholder")
        )

    def _on_start_restore(self) -> None:
        if self._is_restoring:
            return

        if not self.connection.is_connected:
            QMessageBox.warning(self, t("messages.not_connected_title"), t("messages.not_connected_restore_body"))
            return

        backup_file = self.backup_file_edit.text().strip()
        target_db = self.target_db_edit.text().strip()

        if not backup_file:
            QMessageBox.warning(self, t("messages.missing_backup_file_title"), t("messages.missing_backup_file_body"))
            return
        if not target_db:
            QMessageBox.warning(self, t("messages.missing_database_name_title"), t("messages.missing_database_name_body"))
            return

        info_summary = ""
        if self.info_database_value.text() not in (t("restore.value_placeholder"), t("restore.loading"), ""):
            info_summary = t(
                "messages.confirm_restore_info_summary",
                database=self.info_database_value.text(), size=self.info_size_value.text(),
                date=self.info_date_value.text(),
            )
        overwrite_note = t("messages.confirm_restore_overwrite_note") if self.overwrite_checkbox.isChecked() else ""

        confirm = QMessageBox.warning(
            self, t("messages.confirm_restore_title"),
            t("messages.confirm_restore_body", file=backup_file, database=target_db,
              overwrite_note=overwrite_note, info_summary=info_summary),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        options = RestoreOptions(
            backup_file=backup_file,
            target_database=target_db,
            overwrite_existing=self.overwrite_checkbox.isChecked(),
        )

        self.log_panel.clear_log()
        self.progress_bar.setValue(0)
        self._set_restore_running(True)

        self._restore_worker = RestoreWorker(self.connection, options)
        self._restore_worker.progress_changed.connect(self.progress_bar.setValue)
        self._restore_worker.log_message.connect(self._append_log)
        self._restore_worker.time_update.connect(self._on_time_update)
        self._restore_worker.finished_restore.connect(self._on_restore_finished)
        self._restore_worker.start()

    def trigger_start_restore(self) -> None:
        """Public entry point for the Ctrl+R keyboard shortcut."""
        self._on_start_restore()

    def clear_log(self) -> None:
        """Public entry point for the Ctrl+L keyboard shortcut."""
        self.log_panel.clear_log()

    def _on_cancel_restore(self) -> None:
        if self._restore_worker is not None:
            self._restore_worker.request_cancel()
            self.cancel_restore_button.setEnabled(False)
            self.status_text_label.setText(t("restore.status_cancelling"))
            self.operation_status_changed.emit(t("restore.op_cancelling"))
            self._append_log("WARNING", t("restore.log_cancel_requested"))

    def _set_restore_running(self, running: bool) -> None:
        self._is_restoring = running
        self.start_restore_button.setEnabled(not running)
        self.cancel_restore_button.setEnabled(running)
        self.browse_button.setEnabled(not running)
        self.status_text_label.setText(t("restore.status_restoring") if running else t("restore.status_idle"))
        if running:
            self.operation_status_changed.emit(t("restore.op_restoring"))

    def _on_time_update(self, elapsed: str, remaining: str) -> None:
        self.elapsed_value.setText(elapsed)
        self.remaining_value.setText(remaining)

    def _on_restore_finished(self, result: dict) -> None:
        self._set_restore_running(False)
        status = result.get("status")
        if status == "SUCCESS":
            message = t("restore.log_restore_complete", database=result.get("database"))
            self.operation_status_changed.emit(t("restore.op_completed"))
            self.notification_requested.emit(t("messages.notify_restore_completed_title"), message, "success")
            QMessageBox.information(self, t("messages.restore_complete_title"), message)
        elif status == "CANCELLED":
            self.operation_status_changed.emit(t("restore.op_cancelled"))
            QMessageBox.warning(self, t("messages.restore_cancelled_title"), t("messages.restore_cancelled_body"))
        else:
            error_message = result.get("message") or t("restore.unknown_error")
            self.operation_status_changed.emit(t("restore.op_failed"))
            self.notification_requested.emit(t("messages.notify_restore_failed_title"), error_message, "error")
            QMessageBox.critical(self, t("messages.restore_failed_title"), error_message)

    def _append_log(self, level: str, message: str) -> None:
        self.log_panel.append_entry(level, message)
        getattr(self._logger, level.lower(), self._logger.info)(message)

    # ------------------------------------------------------------------
    # Application shutdown
    # ------------------------------------------------------------------
    def has_active_operation(self) -> bool:
        """True if a restore worker thread is currently running."""
        return self._restore_worker is not None and self._restore_worker.isRunning()

    def shutdown(self) -> None:
        """Best-effort cancel-and-wait, called when the application is
        closing so the QThread is never destroyed while still running."""
        if self._restore_worker is not None and self._restore_worker.isRunning():
            self._restore_worker.request_cancel()
            self._restore_worker.wait(5000)
        if self._info_worker is not None and self._info_worker.isRunning():
            self._info_worker.wait(2000)
