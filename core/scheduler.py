"""
Background scheduling for MIKROLENS SQL BACKUP.

In v1.0 this module enforces the retention policy (deleting backups older
than the configured number of days) on a periodic timer. The class is
structured so that v1.5's Windows Task Scheduler / automatic scheduled
backups integration can extend `SchedulerService` without reworking the
call sites in the UI layer.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from core.history import BackupHistoryStore
from core.logger import get_logger
from core.settings import AppSettings

_CHECK_INTERVAL_MS = 60 * 60 * 1000  # hourly


class SchedulerService(QObject):
    """Runs periodic maintenance tasks (currently: backup retention cleanup)."""

    retention_purged = Signal(int)

    def __init__(self, settings: AppSettings, history_store: BackupHistoryStore, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._history_store = history_store
        self._logger = get_logger()
        self._timer = QTimer(self)
        self._timer.setInterval(_CHECK_INTERVAL_MS)
        self._timer.timeout.connect(self.run_retention_check)

    def start(self) -> None:
        self.run_retention_check()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def run_retention_check(self) -> None:
        retention = self._settings.get_section("retention")
        if not retention.get("enabled", False):
            return

        days = int(retention.get("days", 30))
        try:
            removed = self._history_store.purge_older_than(days, delete_files=True)
            if removed:
                self._logger.info("Retention policy removed %d backup(s) older than %d days.", removed, days)
                self.retention_purged.emit(removed)
        except Exception as exc:  # pylint: disable=broad-except
            self._logger.error("Retention check failed: %s", exc)
