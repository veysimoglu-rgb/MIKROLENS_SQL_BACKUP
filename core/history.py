"""
Backup history persistence for MIKROLENS SQL BACKUP.

Stores a JSON-backed log of every backup operation (database, size,
duration, status, file path) so the UI can render the Backup History table
and support "Open Folder" / "Delete Record" / "Export Log" actions.
"""

from __future__ import annotations

import csv
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

from core.logger import get_logger

try:
    import openpyxl
    _HAS_OPENPYXL = True
except ImportError:
    _HAS_OPENPYXL = False

_EXPORT_COLUMNS = ["date", "time", "database", "size_mb", "duration_seconds", "status", "file_path", "message"]
_EXPORT_HEADERS = ["Date", "Time", "Database", "Size (MB)", "Duration (s)", "Status", "File", "Message"]


@dataclass
class BackupHistoryRecord:
    database: str
    file_path: str
    date: str
    time: str
    size_mb: float
    duration_seconds: float
    status: str  # "SUCCESS" | "FAILED" | "CANCELLED"
    message: str = ""
    record_id: str = field(default="")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BackupHistoryStore:
    """Thread-safe JSON store for backup history records."""

    def __init__(self, history_path: str):
        self._path = history_path
        self._lock = threading.RLock()
        self._logger = get_logger()

    def _load_raw(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self._path):
            return []
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            self._logger.error("Failed to read backup history (%s); starting empty.", exc)
            return []

    def _save_raw(self, records: List[Dict[str, Any]]) -> None:
        history_dir = os.path.dirname(self._path)
        if history_dir:
            os.makedirs(history_dir, exist_ok=True)
        tmp_path = self._path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(records, fh, indent=4, ensure_ascii=False)
        os.replace(tmp_path, self._path)

    def add_record(self, record: BackupHistoryRecord) -> None:
        with self._lock:
            records = self._load_raw()
            if not record.record_id:
                record.record_id = f"{len(records) + 1}_{record.database}_{record.date}_{record.time}".replace(" ", "")
            records.append(record.to_dict())
            self._save_raw(records)

    def get_all(self) -> List[Dict[str, Any]]:
        with self._lock:
            records = self._load_raw()
            records.sort(key=lambda r: (r.get("date", ""), r.get("time", "")), reverse=True)
            return records

    def delete_record(self, record_id: str) -> bool:
        with self._lock:
            records = self._load_raw()
            new_records = [r for r in records if r.get("record_id") != record_id]
            if len(new_records) == len(records):
                return False
            self._save_raw(new_records)
            return True

    def clear(self) -> None:
        with self._lock:
            self._save_raw([])

    def export_log(self, export_path: str) -> None:
        with self._lock:
            records = self.get_all()
            with open(export_path, "w", encoding="utf-8") as fh:
                fh.write("Date\tTime\tDatabase\tSize (MB)\tDuration (s)\tStatus\tFile\tMessage\n")
                for r in records:
                    fh.write(
                        f"{r.get('date','')}\t{r.get('time','')}\t{r.get('database','')}\t"
                        f"{r.get('size_mb','')}\t{r.get('duration_seconds','')}\t"
                        f"{r.get('status','')}\t{r.get('file_path','')}\t{r.get('message','')}\n"
                    )

    def export_csv(self, export_path: str) -> None:
        with self._lock:
            records = self.get_all()
        with open(export_path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(_EXPORT_HEADERS)
            for r in records:
                writer.writerow([r.get(col, "") for col in _EXPORT_COLUMNS])

    def export_excel(self, export_path: str) -> None:
        """Export history to a real .xlsx workbook. Requires the optional
        `openpyxl` dependency; raises RuntimeError with a clear message if
        it isn't installed, so the UI can degrade gracefully (e.g. suggest
        CSV export instead) rather than crash."""
        if not _HAS_OPENPYXL:
            raise RuntimeError(
                "Excel export requires the 'openpyxl' package, which is not installed. "
                "Use 'Export CSV' instead, or install openpyxl."
            )
        with self._lock:
            records = self.get_all()

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Backup History"
        sheet.append(_EXPORT_HEADERS)
        for r in records:
            sheet.append([r.get(col, "") for col in _EXPORT_COLUMNS])
        for column_cells in sheet.columns:
            length = max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=10)
            sheet.column_dimensions[column_cells[0].column_letter].width = min(max(length + 2, 10), 60)
        workbook.save(export_path)

    def get_statistics(self) -> Dict[str, Any]:
        """Aggregate stats for the History page's Statistics view."""
        records = self.get_all()
        total = len(records)
        succeeded = sum(1 for r in records if r.get("status") == "SUCCESS")
        failed = sum(1 for r in records if r.get("status") == "FAILED")
        cancelled = sum(1 for r in records if r.get("status") == "CANCELLED")
        total_size_mb = sum(float(r.get("size_mb", 0) or 0) for r in records if r.get("status") == "SUCCESS")
        durations = [float(r.get("duration_seconds", 0) or 0) for r in records if r.get("status") == "SUCCESS"]
        avg_duration = sum(durations) / len(durations) if durations else 0.0
        databases = sorted({r.get("database", "") for r in records if r.get("database")})
        last_backup = f"{records[0].get('date','')} {records[0].get('time','')}".strip() if records else "Never"

        return {
            "total_backups": total,
            "succeeded": succeeded,
            "failed": failed,
            "cancelled": cancelled,
            "success_rate": round((succeeded / total) * 100, 1) if total else 0.0,
            "total_size_mb": round(total_size_mb, 2),
            "average_duration_seconds": round(avg_duration, 1),
            "distinct_databases": len(databases),
            "last_backup": last_backup,
        }

    def purge_older_than(self, days: int, delete_files: bool = True) -> int:
        """Remove history records (and optionally backup files) older than `days`."""
        import datetime

        cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
        with self._lock:
            records = self._load_raw()
            kept: List[Dict[str, Any]] = []
            removed = 0
            for r in records:
                try:
                    record_dt = datetime.datetime.strptime(
                        f"{r.get('date','')} {r.get('time','')}", "%Y-%m-%d %H:%M:%S"
                    )
                except ValueError:
                    kept.append(r)
                    continue
                if record_dt < cutoff:
                    removed += 1
                    if delete_files:
                        file_path = r.get("file_path", "")
                        if file_path and os.path.exists(file_path):
                            try:
                                os.remove(file_path)
                            except OSError as exc:
                                self._logger.warning("Could not delete old backup file %s: %s", file_path, exc)
                else:
                    kept.append(r)
            if removed:
                self._save_raw(kept)
            return removed
