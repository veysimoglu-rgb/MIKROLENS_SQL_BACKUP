"""
Backup execution engine for MIKROLENS SQL BACKUP.

Runs SQL Server BACKUP DATABASE operations on a background QThread so the
UI never freezes, reports live progress by polling sys.dm_exec_requests,
supports cancellation, optional backup verification (RESTORE VERIFYONLY),
and optional ZIP packaging (with optional AES-256 password protection).
"""

from __future__ import annotations

import os
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import pyodbc
from PySide6.QtCore import QThread, Signal

from core.connection import SqlServerConnection, is_valid_identifier, quote_identifier
from core.history import BackupHistoryRecord
from core.logger import get_logger, log_exception

try:
    import pyzipper
    _HAS_PYZIPPER = True
except ImportError:
    _HAS_PYZIPPER = False


@dataclass
class BackupOptions:
    destination_folder: str
    name_pattern: str = "{database}_{date}_{time}.bak"
    compression: bool = True
    verify_backup: bool = True
    overwrite_existing: bool = False
    auto_create_folder: bool = True
    create_zip: bool = False
    encrypt_zip: bool = False
    zip_password: str = ""


def build_backup_filename(pattern: str, database: str, when: Optional[datetime] = None) -> str:
    """Render the backup file name pattern, substituting database/date/time tokens."""
    when = when or datetime.now()
    name = pattern
    name = name.replace("{database}", database)
    name = name.replace("DatabaseName", database)
    name = name.replace("{date}", when.strftime("%Y%m%d"))
    name = name.replace("{time}", when.strftime("%H%M%S"))
    name = name.replace("YYYYMMDD", when.strftime("%Y%m%d"))
    name = name.replace("HHMMSS", when.strftime("%H%M%S"))
    if not name.lower().endswith(".bak"):
        name += ".bak"
    return name


class BackupWorker(QThread):
    """Executes a sequence of database backups on a background thread."""

    progress_overall = Signal(int)
    progress_current = Signal(int)
    database_started = Signal(str)
    database_finished = Signal(dict)
    log_message = Signal(str, str)
    time_update = Signal(str, str)
    all_finished = Signal(bool, int, int)

    POLL_INTERVAL_SECONDS = 1.0

    def __init__(self, connection: SqlServerConnection, databases: List[str],
                 options: BackupOptions, parent=None):
        super().__init__(parent)
        self._connection = connection
        self._databases = databases
        self._options = options
        self._logger = get_logger()
        self._cancel_event = threading.Event()
        self._active_cursor: Optional[pyodbc.Cursor] = None
        self._start_time = 0.0

    def request_cancel(self) -> None:
        self._cancel_event.set()
        if self._active_cursor is not None:
            try:
                self._active_cursor.cancel()
            except pyodbc.Error:
                pass

    def run(self) -> None:
        total = len(self._databases)
        success_count = 0

        try:
            self._start_time = time.monotonic()

            for index, db_name in enumerate(self._databases):
                if self._cancel_event.is_set():
                    self.log_message.emit("WARNING", "Backup cancelled by user.")
                    break

                self.database_started.emit(db_name)
                self.log_message.emit("INFO", f"Starting backup of database '{db_name}'...")

                record = self._backup_single(db_name, index, total)
                self.database_finished.emit(record.to_dict())

                if record.status == "SUCCESS":
                    success_count += 1
                    self.log_message.emit("INFO", f"Backup of '{db_name}' completed successfully.")
                elif record.status == "CANCELLED":
                    self.log_message.emit("WARNING", f"Backup of '{db_name}' was cancelled.")
                    break
                else:
                    self.log_message.emit("ERROR", f"Backup of '{db_name}' failed: {record.message}")

                overall_pct = int(((index + 1) / total) * 100) if total else 100
                self.progress_overall.emit(overall_pct)
        except Exception as exc:  # pylint: disable=broad-except
            # Safety net: guarantees all_finished always fires so the UI never
            # gets stuck in the "backup running" state after an unexpected error.
            log_exception(exc, context="BackupWorker.run")
            self.log_message.emit("ERROR", f"Unexpected error during backup: {exc}")

        overall_success = success_count == total and total > 0
        self.all_finished.emit(overall_success, success_count, total)

    def _backup_single(self, db_name: str, index: int, total: int) -> BackupHistoryRecord:
        started_at = datetime.now()
        t0 = time.monotonic()

        if not is_valid_identifier(db_name):
            return BackupHistoryRecord(
                database=db_name, file_path="", date=started_at.strftime("%Y-%m-%d"),
                time=started_at.strftime("%H:%M:%S"), size_mb=0, duration_seconds=0,
                status="FAILED", message="Invalid database name.",
            )

        dest_folder = self._options.destination_folder
        try:
            if self._options.auto_create_folder:
                os.makedirs(dest_folder, exist_ok=True)
            elif not os.path.isdir(dest_folder):
                raise FileNotFoundError(f"Destination folder does not exist: {dest_folder}")
        except OSError as exc:
            return self._failed_record(db_name, started_at, t0, f"Could not prepare destination folder: {exc}")

        file_name = build_backup_filename(self._options.name_pattern, db_name, started_at)
        file_path = os.path.join(dest_folder, file_name)

        if os.path.exists(file_path) and not self._options.overwrite_existing:
            return self._failed_record(
                db_name, started_at, t0,
                f"Backup file already exists and 'Overwrite Existing' is disabled: {file_path}",
            )

        try:
            conn = self._connection.new_admin_connection()
        except Exception as exc:  # pylint: disable=broad-except
            return self._failed_record(db_name, started_at, t0, f"Could not open backup connection: {exc}")

        try:
            try:
                spid = conn.cursor().execute("SELECT @@SPID AS spid").fetchone().spid
                stop_poll = threading.Event()
                poll_thread = threading.Thread(
                    target=self._poll_progress,
                    args=(spid, stop_poll, index, total),
                    daemon=True,
                )
                poll_thread.start()

                cursor = conn.cursor()
                self._active_cursor = cursor
                try:
                    sql = self._build_backup_sql(db_name, file_path)
                    cursor.execute(sql)
                except pyodbc.Error as exc:
                    stop_poll.set()
                    poll_thread.join(timeout=5)
                    if self._cancel_event.is_set():
                        self._cleanup_partial_file(file_path)
                        return self._record(db_name, file_path, started_at, t0, "CANCELLED", "Cancelled by user.")
                    self._cleanup_partial_file(file_path)
                    return self._failed_record(db_name, started_at, t0, self._friendly_backup_error(exc))
                finally:
                    self._active_cursor = None

                stop_poll.set()
                poll_thread.join(timeout=5)
                self.progress_current.emit(100)

                if self._options.verify_backup:
                    self.log_message.emit("INFO", f"Verifying backup for '{db_name}'...")
                    try:
                        conn.cursor().execute(
                            "RESTORE VERIFYONLY FROM DISK = ?", (file_path,)
                        )
                    except pyodbc.Error as exc:
                        self._cleanup_partial_file(file_path)
                        return self._failed_record(
                            db_name, started_at, t0, f"Backup verification failed: {exc}"
                        )
            except pyodbc.Error as exc:
                self._cleanup_partial_file(file_path)
                return self._failed_record(db_name, started_at, t0, f"Backup failed: {exc}")
        finally:
            try:
                conn.close()
            except pyodbc.Error:
                pass

        size_mb = round(os.path.getsize(file_path) / (1024 * 1024), 2) if os.path.exists(file_path) else 0.0

        if self._options.create_zip:
            try:
                zip_path = self._zip_backup(file_path)
                self.log_message.emit("INFO", f"Created archive: {zip_path}")
            except Exception as exc:  # pylint: disable=broad-except
                self.log_message.emit("WARNING", f"ZIP creation failed for '{db_name}': {exc}")

        return self._record(db_name, file_path, started_at, t0, "SUCCESS", "", size_mb)

    def _build_backup_sql(self, db_name: str, file_path: str) -> str:
        quoted_db = quote_identifier(db_name)
        options = ["STATS = 5", "CHECKSUM"]
        options.append("COMPRESSION" if self._options.compression else "NO_COMPRESSION")
        options.append("INIT" if self._options.overwrite_existing else "NOINIT")
        options_sql = ", ".join(options)
        safe_path = file_path.replace("'", "''")
        return (
            f"BACKUP DATABASE {quoted_db} TO DISK = N'{safe_path}' "
            f"WITH {options_sql}, NAME = N'{db_name} Full Backup'"
        )

    def _poll_progress(self, spid: int, stop_event: threading.Event, index: int, total: int) -> None:
        try:
            monitor_conn = self._connection.new_admin_connection()
        except Exception:  # pylint: disable=broad-except
            return

        try:
            monitor_conn.timeout = 5  # bound each polling query so this thread always exits promptly
            cursor = monitor_conn.cursor()
            while not stop_event.is_set():
                try:
                    cursor.execute(
                        "SELECT percent_complete FROM sys.dm_exec_requests WHERE session_id = ?",
                        (spid,),
                    )
                    row = cursor.fetchone()
                    pct = int(row.percent_complete) if row and row.percent_complete else 0
                    self.progress_current.emit(pct)

                    elapsed = time.monotonic() - self._start_time
                    base_pct = (index / total) if total else 0
                    current_fraction = (pct / 100.0) / total if total else 0
                    overall_fraction = base_pct + current_fraction
                    remaining = (elapsed / overall_fraction - elapsed) if overall_fraction > 0.001 else 0
                    self.time_update.emit(self._format_duration(elapsed), self._format_duration(remaining))
                except Exception:  # pylint: disable=broad-except
                    # Any failure here (query error, timeout, connection drop) should
                    # silently stop progress polling rather than crash this thread;
                    # the main backup operation is unaffected since it uses its own connection.
                    break
                stop_event.wait(self.POLL_INTERVAL_SECONDS)
        finally:
            try:
                monitor_conn.close()
            except pyodbc.Error:
                pass

    def _cleanup_partial_file(self, file_path: str) -> None:
        """Remove an incomplete/corrupt backup file left behind by a failed or
        cancelled BACKUP DATABASE statement, so it can never be mistaken for
        a valid, restorable backup."""
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
                self._logger.warning("Removed incomplete backup file: %s", file_path)
            except OSError as exc:
                self._logger.warning("Could not remove incomplete backup file %s: %s", file_path, exc)

    def _zip_backup(self, file_path: str) -> str:
        zip_path = file_path + ".zip"
        arcname = os.path.basename(file_path)

        if self._options.encrypt_zip and self._options.zip_password:
            if not _HAS_PYZIPPER:
                raise RuntimeError("pyzipper is required for ZIP encryption but is not installed.")
            with pyzipper.AESZipFile(
                zip_path, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES
            ) as zf:
                zf.setpassword(self._options.zip_password.encode("utf-8"))
                zf.write(file_path, arcname)
        else:
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(file_path, arcname)

        return zip_path

    @staticmethod
    def _format_duration(seconds: float) -> str:
        seconds = max(0, int(seconds))
        hours, rem = divmod(seconds, 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _record(self, db_name: str, file_path: str, started_at: datetime, t0: float,
                status: str, message: str, size_mb: float = 0.0) -> BackupHistoryRecord:
        return BackupHistoryRecord(
            database=db_name,
            file_path=file_path,
            date=started_at.strftime("%Y-%m-%d"),
            time=started_at.strftime("%H:%M:%S"),
            size_mb=size_mb,
            duration_seconds=round(time.monotonic() - t0, 2),
            status=status,
            message=message,
        )

    def _failed_record(self, db_name: str, started_at: datetime, t0: float, message: str) -> BackupHistoryRecord:
        self._logger.error("Backup failed for '%s': %s", db_name, message)
        return self._record(db_name, "", started_at, t0, "FAILED", message)

    @staticmethod
    def _friendly_backup_error(exc: pyodbc.Error) -> str:
        message = str(exc)
        if "Cannot open backup device" in message:
            return "Cannot open the destination file. Check folder permissions and available disk space."
        if "Operation cancelled" in message or "HY008" in message:
            return "Backup operation was cancelled."
        return f"Backup error: {message}"
