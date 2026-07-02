"""
Small reusable UI components shared across pages: a compact LED-style
connection indicator and a colorized, auto-scrolling log view. Purely
presentational - no business logic lives here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QTextCursor
from PySide6.QtWidgets import QTextEdit, QWidget

from core.i18n import t
from ui.theme import COLOR_ERROR, COLOR_INFO, COLOR_SUCCESS, COLOR_TEXT_MUTED, COLOR_WARNING

_LOG_COLORS = {
    "SUCCESS": COLOR_SUCCESS,
    "INFO": COLOR_INFO,
    "WARNING": COLOR_WARNING,
    "ERROR": COLOR_ERROR,
}

# Internal canonical level -> translated display word shown in the log line.
# Filtering/coloring always use the English canonical key above; only the
# rendered word is translated.
_LOG_LEVEL_DISPLAY_KEYS = {
    "SUCCESS": "log.level_success",
    "INFO": "log.level_info",
    "WARNING": "log.level_warning",
    "ERROR": "log.level_error",
}

# Messages logged at INFO level that actually represent a successful
# outcome are re-colored green in the log, matching the requested
# Green/Orange/Red/Blue = Success/Warning/Error/Information convention.
_SUCCESS_HINTS = ("completed successfully", "backup complete", "restored successfully", "restore complete")


def resolve_level(level: str, message: str) -> str:
    """Upgrade a plain "INFO" level to "SUCCESS" when the message text
    describes a successful outcome. Shared by LogView and LogPanel so both
    apply the exact same coloring/filtering rule."""
    level = level.upper()
    if level == "INFO" and any(hint in message.lower() for hint in _SUCCESS_HINTS):
        return "SUCCESS"
    return level


class StatusLED(QWidget):
    """A small filled circle indicating connected (green) / disconnected (gray-red) state."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._connected = False
        self.setFixedSize(QSize(12, 12))

    def set_connected(self, connected: bool) -> None:
        if self._connected != connected:
            self._connected = connected
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(COLOR_SUCCESS if self._connected else "#6E6E6E")
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        painter.end()


class LogView(QTextEdit):
    """Read-only, timestamped, color-coded log panel with auto-scroll."""

    MAX_LINES = 3000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self._line_count = 0
        self.auto_scroll_enabled = True

    def set_auto_scroll(self, enabled: bool) -> None:
        self.auto_scroll_enabled = enabled
        if enabled:
            self._scroll_to_bottom()

    def append_entry(self, level: str, message: str, timestamp: Optional[str] = None) -> None:
        level = resolve_level(level, message)
        color = _LOG_COLORS.get(level, COLOR_TEXT_MUTED)
        display_level = t(_LOG_LEVEL_DISPLAY_KEYS[level]) if level in _LOG_LEVEL_DISPLAY_KEYS else level
        timestamp = timestamp or datetime.now().strftime("%H:%M:%S")

        html = (
            f'<span style="color:{COLOR_TEXT_MUTED};">[{timestamp}]</span> '
            f'<span style="color:{color}; font-weight:600;">{display_level}</span> '
            f'<span style="color:{color};">{self._escape(message)}</span>'
        )
        self.append(html)
        self._line_count += 1
        self._trim_if_needed()
        if self.auto_scroll_enabled:
            self._scroll_to_bottom()

    def clear_log(self) -> None:
        self.clear()
        self._line_count = 0

    def _trim_if_needed(self) -> None:
        if self._line_count <= self.MAX_LINES:
            return
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(
            QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.KeepAnchor,
            self._line_count - self.MAX_LINES,
        )
        cursor.removeSelectedText()
        self._line_count = self.MAX_LINES

    def _scroll_to_bottom(self) -> None:
        scrollbar = self.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @staticmethod
    def _escape(text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
