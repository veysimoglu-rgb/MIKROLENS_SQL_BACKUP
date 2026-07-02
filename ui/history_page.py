"""
Backup History page: a dedicated, full-size view of every past backup
operation, with search/filter, Open Folder / Open Backup / Delete /
Export (CSV & Excel) / Retention Cleanup / Statistics actions. Reads from
the same BackupHistoryStore the Backup page writes to. All user-visible
text is looked up through core.i18n.t().
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.history import BackupHistoryStore
from core.i18n import t
from core.logger import get_logger
from core.settings import AppSettings
from ui.icons import get_icon, icon
from ui.theme import COLOR_ERROR, COLOR_SUCCESS, COLOR_WARNING, MARGIN_OUTER, SPACING_MIN, SPACING_PREFERRED

_STATUS_COLORS = {
    "SUCCESS": COLOR_SUCCESS,
    "FAILED": COLOR_ERROR,
    "CANCELLED": COLOR_WARNING,
}


class HistoryPage(QWidget):
    """Standalone History tab: browse, filter, open, delete, and export backup records."""

    def __init__(self, history_store: BackupHistoryStore, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._history_store = history_store
        self._settings = settings
        self._logger = get_logger()
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER)
        outer.setSpacing(SPACING_PREFERRED)

        box = QGroupBox(t("history.card_title"))
        box.setObjectName("Card")
        layout = QVBoxLayout(box)
        layout.setSpacing(SPACING_MIN)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.record_count_label = QLabel(t("history.record_count_plural", count=0))
        self.record_count_label.setProperty("role", "muted")

        # Icon-only toolbar buttons (tooltips carry the full label): keeps
        # the toolbar compact regardless of how long a given language's
        # labels are, matching the History/Live Log toolbar convention and
        # avoiding overflow at the minimum supported window width.
        self.refresh_button = QPushButton(icon("refresh"), "")
        self.refresh_button.setObjectName("IconButton")
        self.refresh_button.setToolTip(t("history.refresh_button"))
        self.open_folder_button = QPushButton(icon("folder"), "")
        self.open_folder_button.setObjectName("IconButton")
        self.open_folder_button.setToolTip(t("history.open_folder_button"))
        self.open_backup_button = QPushButton(icon("database"), "")
        self.open_backup_button.setObjectName("IconButton")
        self.open_backup_button.setToolTip(t("history.open_backup_tooltip"))
        self.delete_button = QPushButton(get_icon("delete", COLOR_ERROR), "")
        self.delete_button.setObjectName("IconButton")
        self.delete_button.setToolTip(t("history.delete_button"))
        self.retention_button = QPushButton(icon("cancel"), "")
        self.retention_button.setObjectName("IconButton")
        self.retention_button.setToolTip(t("history.retention_tooltip"))
        self.statistics_button = QPushButton(icon("details"), "")
        self.statistics_button.setObjectName("IconButton")
        self.statistics_button.setToolTip(t("history.statistics_button"))
        self.export_csv_button = QPushButton(icon("export"), "")
        self.export_csv_button.setObjectName("IconButton")
        self.export_csv_button.setToolTip(t("history.export_csv_button"))
        self.export_excel_button = QPushButton(icon("export"), "")
        self.export_excel_button.setObjectName("IconButton")
        self.export_excel_button.setToolTip(t("history.export_excel_button"))

        self.refresh_button.clicked.connect(self.refresh)
        self.open_folder_button.clicked.connect(self._on_open_folder)
        self.open_backup_button.clicked.connect(self._on_open_backup)
        self.delete_button.clicked.connect(self._on_delete_record)
        self.retention_button.clicked.connect(self._on_retention_cleanup)
        self.statistics_button.clicked.connect(self._on_show_statistics)
        self.export_csv_button.clicked.connect(self._on_export_csv)
        self.export_excel_button.clicked.connect(self._on_export_excel)

        toolbar.addWidget(self.record_count_label)
        toolbar.addStretch()
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.statistics_button)
        toolbar.addWidget(self.retention_button)
        toolbar.addWidget(self.open_folder_button)
        toolbar.addWidget(self.open_backup_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addWidget(self.export_csv_button)
        toolbar.addWidget(self.export_excel_button)
        layout.addLayout(toolbar)

        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(t("history.search_placeholder"))
        self.search_edit.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.search_edit, 1)

        self.status_filter_combo = QComboBox()
        for key, canonical in (
            ("history.filter_all", "ALL"), ("history.filter_success", "SUCCESS"),
            ("history.filter_failed", "FAILED"), ("history.filter_cancelled", "CANCELLED"),
        ):
            self.status_filter_combo.addItem(t(key), canonical)
        self.status_filter_combo.currentIndexChanged.connect(self._apply_filter)
        search_row.addWidget(self.status_filter_combo)
        layout.addLayout(search_row)

        columns = [
            t("history.col_date"), t("history.col_database"), t("history.col_size"),
            t("history.col_duration"), t("history.col_status"), t("history.col_destination"),
        ]
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(90)
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(1, 160)
        self.table.setColumnWidth(2, 100)
        self.table.setColumnWidth(3, 110)
        self.table.setColumnWidth(4, 100)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(420)
        layout.addWidget(self.table)

        outer.addWidget(box)

    def refresh(self) -> None:
        self.table.setSortingEnabled(False)
        records = self._history_store.get_all()
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            date_time = f"{record.get('date', '')} {record.get('time', '')}".strip()
            self.table.setItem(row, 0, QTableWidgetItem(date_time))
            self.table.setItem(row, 1, QTableWidgetItem(record.get("database", "")))
            self.table.setItem(row, 2, QTableWidgetItem(f"{record.get('size_mb', 0):.2f}"))
            self.table.setItem(row, 3, QTableWidgetItem(f"{record.get('duration_seconds', 0):.1f}"))

            status_item = QTableWidgetItem(record.get("status", ""))
            status_item.setForeground(QColor(_STATUS_COLORS.get(record.get("status", ""), "#F0F0F0")))
            self.table.setItem(row, 4, status_item)

            self.table.setItem(row, 5, QTableWidgetItem(record.get("file_path", "")))
            self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, record.get("record_id"))

        self.table.setSortingEnabled(True)
        self._apply_filter()
        count = len(records)
        key = "history.record_count_singular" if count == 1 else "history.record_count_plural"
        self.record_count_label.setText(t(key, count=count))

    def _apply_filter(self) -> None:
        search_text = self.search_edit.text().strip().lower()
        status_filter = self.status_filter_combo.currentData()

        for row in range(self.table.rowCount()):
            db_item = self.table.item(row, 1)
            status_item = self.table.item(row, 4)
            visible = True
            if search_text and db_item and search_text not in db_item.text().lower():
                visible = False
            if visible and status_filter != "ALL" and status_item:
                if status_item.text().upper() != status_filter:
                    visible = False
            self.table.setRowHidden(row, not visible)

    def _selected_record(self) -> Optional[dict]:
        row = self.table.currentRow()
        if row < 0:
            return None
        record_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        for record in self._history_store.get_all():
            if record.get("record_id") == record_id:
                return record
        return None

    def _on_open_folder(self) -> None:
        record = self._selected_record()
        if not record or not record.get("file_path"):
            QMessageBox.information(self, t("messages.open_folder_title"), t("messages.open_folder_no_record"))
            return
        folder = os.path.dirname(record["file_path"])
        if not os.path.isdir(folder):
            QMessageBox.warning(self, t("messages.folder_not_found_title"), t("messages.folder_not_found_body", folder=folder))
            return
        try:
            if sys.platform == "win32":
                os.startfile(folder)  # nosec - trusted local path from our own history store
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError as exc:
            self._logger.error("Could not open folder %s: %s", folder, exc)
            QMessageBox.warning(self, t("messages.could_not_open_folder_title"), t("messages.could_not_open_folder_body", error=exc))

    def _on_open_backup(self) -> None:
        record = self._selected_record()
        if not record or not record.get("file_path"):
            QMessageBox.information(self, t("messages.open_backup_title"), t("messages.open_backup_no_record"))
            return
        file_path = record["file_path"]
        if not os.path.isfile(file_path):
            QMessageBox.warning(self, t("messages.file_not_found_title"), t("messages.file_not_found_body", file=file_path))
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", file_path])  # nosec - trusted local path
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(file_path)])
        except OSError as exc:
            self._logger.error("Could not reveal backup file %s: %s", file_path, exc)
            QMessageBox.warning(self, t("messages.could_not_open_file_title"), t("messages.could_not_open_file_body", error=exc))

    def _on_delete_record(self) -> None:
        record = self._selected_record()
        if not record:
            QMessageBox.information(self, t("messages.delete_record_title"), t("messages.delete_record_select_body"))
            return
        confirm = QMessageBox.question(
            self, t("messages.delete_record_title"),
            t("messages.delete_record_confirm_body", database=record.get("database")),
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self._history_store.delete_record(record.get("record_id", ""))
            self.refresh()

    def _on_retention_cleanup(self) -> None:
        default_days = int(self._settings.get_section("retention").get("days", 30))
        days, ok = QInputDialog.getInt(
            self, t("messages.retention_title"), t("messages.retention_prompt"),
            default_days, 1, 3650,
        )
        if not ok:
            return
        confirm = QMessageBox.question(
            self, t("messages.retention_confirm_title"),
            t("messages.retention_confirm_body", days=days),
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        removed = self._history_store.purge_older_than(days, delete_files=True)
        self.refresh()
        QMessageBox.information(self, t("messages.retention_complete_title"),
                                 t("messages.retention_complete_body", count=removed, days=days))

    def _on_show_statistics(self) -> None:
        stats = self._history_store.get_statistics()
        # core.history.get_statistics() returns the sentinel "Never" (English,
        # by design - core stays free of UI/locale concerns); translate it
        # for display here at the UI boundary only.
        last_backup = t("history.stats_never") if stats["last_backup"] == "Never" else stats["last_backup"]
        QMessageBox.information(
            self, t("messages.statistics_title"),
            f"{t('history.stats_total_label')}: {stats['total_backups']}\n"
            f"{t('history.stats_succeeded_label')}: {stats['succeeded']}\n"
            f"{t('history.stats_failed_label')}: {stats['failed']}\n"
            f"{t('history.stats_cancelled_label')}: {stats['cancelled']}\n"
            f"{t('history.stats_success_rate_label')}: {stats['success_rate']}%\n"
            f"{t('history.stats_total_size_label')}: {stats['total_size_mb']:.1f} MB\n"
            f"{t('history.stats_avg_duration_label')}: {stats['average_duration_seconds']:.1f} s\n"
            f"{t('history.stats_distinct_db_label')}: {stats['distinct_databases']}\n"
            f"{t('history.stats_last_backup_label')}: {last_backup}",
        )

    def _on_export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, t("history.export_csv_button"), "backup_history.csv", "CSV Files (*.csv)")
        if path:
            self._history_store.export_csv(path)
            QMessageBox.information(self, t("messages.export_complete_title"), t("messages.export_complete_generic_body", path=path))

    def _on_export_excel(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, t("history.export_excel_button"), "backup_history.xlsx", "Excel Files (*.xlsx)")
        if not path:
            return
        try:
            self._history_store.export_excel(path)
            QMessageBox.information(self, t("messages.export_complete_title"), t("messages.export_complete_generic_body", path=path))
        except RuntimeError as exc:
            QMessageBox.warning(self, t("messages.excel_unavailable_title"), str(exc))
