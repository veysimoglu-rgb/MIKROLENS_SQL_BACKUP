"""
Reusable "live log" panel: a titled card containing a toolbar (search,
level filter, auto-scroll, pause, clear, copy, save, open log folder) and
a colorized log view. Used identically by the Backup and Restore pages so
the log UI (and its behavior) only needs to be built and fixed once.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import List

from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.i18n import t
from core.logger import get_logger
from ui.icons import icon
from ui.theme import SPACING_MIN
from ui.widgets import LogView, resolve_level

# (display translation key, canonical filter value) - canonical value is
# compared against entry.level (always English) so filtering keeps working
# no matter which language the combo box is currently displaying.
_FILTER_LEVELS = [
    ("log.filter_all", "ALL"),
    ("log.filter_success", "SUCCESS"),
    ("log.filter_info", "INFO"),
    ("log.filter_warning", "WARNING"),
    ("log.filter_error", "ERROR"),
]


@dataclass
class _LogEntry:
    timestamp: str
    level: str
    message: str


class LogPanel(QGroupBox):
    """A titled log card with search/filter/pause/export controls."""

    MAX_ENTRIES = 3000

    def __init__(self, title: str = "", log_folder: str = "", parent=None):
        super().__init__(title or t("backup.card_log"), parent)
        self.setObjectName("Card")
        self._logger = get_logger()
        self._entries: List[_LogEntry] = []
        self._paused = False
        self._log_folder = log_folder
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING_MIN)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(t("log.search_placeholder"))
        self.search_edit.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search_edit, 1)

        self.filter_combo = QComboBox()
        for key, canonical in _FILTER_LEVELS:
            self.filter_combo.addItem(t(key), canonical)
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        toolbar.addWidget(self.filter_combo)

        # Icon-only toolbar buttons: keeps the toolbar compact regardless of
        # how long a given language's labels are (full labels are still
        # available as tooltips), and avoids the row overflowing at the
        # minimum supported window width in longer languages.
        self.autoscroll_button = QPushButton(icon("refresh"), "")
        self.autoscroll_button.setObjectName("IconButton")
        self.autoscroll_button.setCheckable(True)
        self.autoscroll_button.setChecked(True)
        self.autoscroll_button.setToolTip(t("log.autoscroll_tooltip"))
        self.autoscroll_button.toggled.connect(self._on_autoscroll_toggled)
        toolbar.addWidget(self.autoscroll_button)

        self.pause_button = QPushButton(icon("pause"), "")
        self.pause_button.setObjectName("IconButton")
        self.pause_button.setCheckable(True)
        self.pause_button.setToolTip(t("log.pause_tooltip"))
        self.pause_button.toggled.connect(self._on_pause_toggled)
        toolbar.addWidget(self.pause_button)

        self.clear_button = QPushButton(icon("delete"), "")
        self.clear_button.setObjectName("IconButton")
        self.clear_button.setToolTip(t("log.clear_tooltip"))
        self.clear_button.clicked.connect(self.clear_log)
        toolbar.addWidget(self.clear_button)

        self.copy_button = QPushButton(icon("details"), "")
        self.copy_button.setObjectName("IconButton")
        self.copy_button.setToolTip(t("log.copy_tooltip"))
        self.copy_button.clicked.connect(self._on_copy)
        toolbar.addWidget(self.copy_button)

        self.save_button = QPushButton(icon("export"), "")
        self.save_button.setObjectName("IconButton")
        self.save_button.setToolTip(t("log.save_tooltip"))
        self.save_button.clicked.connect(self._on_save)
        toolbar.addWidget(self.save_button)

        self.open_folder_button = QPushButton(icon("folder"), "")
        self.open_folder_button.setObjectName("IconButton")
        self.open_folder_button.setToolTip(t("log.open_folder_tooltip"))
        self.open_folder_button.clicked.connect(self._on_open_log_folder)
        toolbar.addWidget(self.open_folder_button)

        layout.addLayout(toolbar)

        self.text_view = LogView()
        self.text_view.setMinimumHeight(180)
        layout.addWidget(self.text_view)

    # ------------------------------------------------------------------
    # Public API (mirrors the old LogView usage so pages don't need to change)
    # ------------------------------------------------------------------
    def append_entry(self, level: str, message: str) -> None:
        resolved_level = resolve_level(level, message)
        entry = _LogEntry(datetime.now().strftime("%H:%M:%S"), resolved_level, message)
        self._entries.append(entry)
        if len(self._entries) > self.MAX_ENTRIES:
            self._entries = self._entries[-self.MAX_ENTRIES:]

        if not self._paused and self._entry_matches_filter(entry):
            self.text_view.append_entry(entry.level, entry.message, timestamp=entry.timestamp)

    def clear_log(self) -> None:
        self._entries.clear()
        self.text_view.clear_log()

    # ------------------------------------------------------------------
    # Toolbar behavior
    # ------------------------------------------------------------------
    def _entry_matches_filter(self, entry: _LogEntry) -> bool:
        level_filter = self.filter_combo.currentData()
        if level_filter != "ALL" and entry.level.upper() != level_filter:
            return False
        search_text = self.search_edit.text().strip().lower()
        if search_text and search_text not in entry.message.lower():
            return False
        return True

    def _apply_filter(self) -> None:
        self.text_view.clear_log()
        for entry in self._entries:
            if self._entry_matches_filter(entry):
                self.text_view.append_entry(entry.level, entry.message, timestamp=entry.timestamp)

    def _on_autoscroll_toggled(self, checked: bool) -> None:
        self.text_view.set_auto_scroll(checked)

    def _on_pause_toggled(self, checked: bool) -> None:
        self._paused = checked
        self.pause_button.setToolTip(t("log.resume_button") if checked else t("log.pause_tooltip"))
        if not checked:
            # Catch up on anything that arrived while paused.
            self._apply_filter()

    def _on_copy(self) -> None:
        QApplication.clipboard().setText(self.text_view.toPlainText())

    def _on_save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, t("log.save_dialog_title"), "log.txt", "Text Files (*.txt);;All Files (*)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.text_view.toPlainText())
            QMessageBox.information(self, t("log.save_success_title"), t("log.save_success_body", path=path))
        except OSError as exc:
            QMessageBox.warning(self, t("log.save_failed_title"), t("log.save_failed_body", error=exc))

    def _on_open_log_folder(self) -> None:
        log_folder = self._log_folder or os.path.join(
            os.path.abspath(os.path.dirname(os.path.dirname(__file__))), "logs"
        )
        if not os.path.isdir(log_folder):
            QMessageBox.warning(self, t("log.folder_not_found_title"), t("log.folder_not_found_body", folder=log_folder))
            return
        try:
            if sys.platform == "win32":
                os.startfile(log_folder)  # nosec - trusted local application path
            else:
                import subprocess
                subprocess.Popen(["xdg-open", log_folder])
        except OSError as exc:
            self._logger.error("Could not open log folder %s: %s", log_folder, exc)
            QMessageBox.warning(self, t("log.could_not_open_title"), t("log.could_not_open_body", error=exc))
