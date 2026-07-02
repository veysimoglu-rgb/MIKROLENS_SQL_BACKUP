"""
Restore execution engine for MIKROLENS SQL BACKUP.

Runs SQL Server RESTORE DATABASE operations on a background QThread,
automatically remapping logical data/log files to the target server's
default paths (so a backup taken on one machine can be restored on
another), reports live progress, and supports cancellation.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import asdict, dataclass
from typing import List, Optional

import pyodbc
from PySide6.QtCore import QThread, Signal

from core.connection import SqlServerConnection, is_valid_identifier, quote_identifier
from core.logger import get_logger, log_exception


@dataclass
class RestoreOptions:
    backup_file: str
    target_database: str
    overwrite_existing: bool = False


@dataclass
class RestoreResult:
    database: str
    backup_file: str
    status: str  # "SUCCESS" | "FAILED" | "CANCELLED"
    message: str = ""
    duration_seconds: float = 0.0


@dataclass
class BackupFileInfo:
    """Read-only metadata about a .bak file, previewed before restoring."""
    database_name: str
    backup_size_mb: float
    backup_start: str
    backup_finish: str
    sql_server_version: str
    recovery_model: str
    is_compressed: bool
    file_count: int
    estimated_restore_seconds: float


# Rough, clearly-labeled-as-an-estimate throughput assumption used only to
# give the user a ballpark restore duration before they commit; the actual
# restore always uses RestoreWorker's live progress, never this estimate.
_ASSUMED_RESTORE_MB_PER_SECOND = 40.0


def read_backup_info(connection: SqlServerConnection, backup_file: str) -> BackupFileInfo:
    """Read header metadata from a .bak file via RESTORE HEADERONLY/FILELISTONLY.

    Purely read-only (no RESTORE DATABASE is issued) - safe to call before
    the user confirms a restore, to show what the backup actually contains.
    Raises ConnectionError_/pyodbc.Error on failure; callers should catch
    and display a friendly message.
    """
    conn = connection.new_admin_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("RESTORE HEADERONLY FROM DISK = ?", (backup_file,))
        header = cursor.fetchone()
        if header is None:
            raise ValueError("The file does not appear to be a valid SQL Server backup.")

        columns = {desc[0] for desc in cursor.description}

        def _get(col_name, default=None):
            return getattr(header, col_name, default) if col_name in columns else default

        cursor2 = conn.cursor()
        cursor2.execute("RESTORE FILELISTONLY FROM DISK = ?", (backup_file,))
        file_count = len(cursor2.fetchall())

        backup_size_bytes = _get("BackupSize", 0) or 0
        backup_size_mb = round(float(backup_size_bytes) / (1024 * 1024), 2)

        major = _get("SoftwareVersionMajor", "")
        minor = _get("SoftwareVersionMinor", "")
        version = f"{major}.{minor}" if major != "" else "Unknown"

        compressed_flag = _get("Compressed", 0)
        is_compressed = bool(compressed_flag)

        estimated_seconds = (
            backup_size_mb / _ASSUMED_RESTORE_MB_PER_SECOND if backup_size_mb > 0 else 0.0
        )

        return BackupFileInfo(
            database_name=str(_get("DatabaseName", "Unknown")),
            backup_size_mb=backup_size_mb,
            backup_start=str(_get("BackupStartDate", "")),
            backup_finish=str(_get("BackupFinishDate", "")),
            sql_server_version=version,
            recovery_model=str(_get("RecoveryModel", "")),
            is_compressed=is_compressed,
            file_count=file_count,
            estimated_restore_seconds=estimated_seconds,
        )
    finally:
        try:
            conn.close()
        except pyodbc.Error:
            pass


class BackupInfoWorker(QThread):
    """Runs read_backup_info() off the UI thread for the Restore page's preview panel."""

    finished_info = Signal(bool, object, str)

    def __init__(self, connection: SqlServerConnection, backup_file: str, parent=None):
        super().__init__(parent)
        self._connection = connection
        self._backup_file = backup_file

    def run(self) -> None:
        try:
            info = read_backup_info(self._connection, self._backup_file)
            self.finished_info.emit(True, info, "")
        except Exception as exc:  # pylint: disable=broad-except
            self.finished_info.emit(False, None, str(exc))


class RestoreWorker(QThread):
    """Executes a single database restore on a background thread."""

    progress_changed = Signal(int)
    log_message = Signal(str, str)
    time_update = Signal(str, str)
    finished_restore = Signal(dict)

    POLL_INTERVAL_SECONDS = 1.0

    def __init__(self, connection: SqlServerConnection, options: RestoreOptions, parent=None):
        super().__init__(parent)
        self._connection = connection
        self._options = options
        self._logger = get_logger()
        self._cancel_event = threading.Event()
        self._active_cursor: Optional[pyodbc.Cursor] = None

    def request_cancel(self) -> None:
        self._cancel_event.set()
        if self._active_cursor is not None:
            try:
                self._active_cursor.cancel()
            except pyodbc.Error:
                pass

    def run(self) -> None:
        t0 = time.monotonic()
        db_name = self._options.target_database
        backup_file = self._options.backup_file

        try:
            self._run_restore(db_name, backup_file, t0)
        except Exception as exc:  # pylint: disable=broad-except
            # Safety net: guarantees finished_restore always fires so the UI
            # never gets stuck in the "restore running" state.
            log_exception(exc, context="RestoreWorker.run")
            self._emit_result(db_name, backup_file, "FAILED", f"Unexpected error during restore: {exc}", t0)

    def _run_restore(self, db_name: str, backup_file: str, t0: float) -> None:
        if not is_valid_identifier(db_name):
            self._emit_result(db_name, backup_file, "FAILED", "Invalid target database name.", t0)
            return

        if not os.path.exists(backup_file):
            self._emit_result(db_name, backup_file, "FAILED", f"Backup file not found: {backup_file}", t0)
            return

        try:
            conn = self._connection.new_admin_connection()
        except Exception as exc:  # pylint: disable=broad-except
            self._emit_result(db_name, backup_file, "FAILED", f"Could not open restore connection: {exc}", t0)
            return

        try:
            try:
                self.log_message.emit("INFO", f"Reading backup file list for '{backup_file}'...")
                move_clauses = self._build_move_clauses(conn, backup_file)

                spid = conn.cursor().execute("SELECT @@SPID AS spid").fetchone().spid
                stop_poll = threading.Event()
                poll_thread = threading.Thread(
                    target=self._poll_progress, args=(spid, stop_poll), daemon=True
                )
                poll_thread.start()

                cursor = conn.cursor()
                self._active_cursor = cursor
                try:
                    sql = self._build_restore_sql(db_name, backup_file, move_clauses)
                    self.log_message.emit("INFO", f"Starting restore of '{db_name}'...")
                    cursor.execute(sql)
                except pyodbc.Error as exc:
                    stop_poll.set()
                    poll_thread.join(timeout=5)
                    if self._cancel_event.is_set():
                        self._emit_result(db_name, backup_file, "CANCELLED", "Cancelled by user.", t0)
                    else:
                        self._emit_result(db_name, backup_file, "FAILED", self._friendly_restore_error(exc), t0)
                    return
                finally:
                    self._active_cursor = None

                stop_poll.set()
                poll_thread.join(timeout=5)
                self.progress_changed.emit(100)

            except pyodbc.Error as exc:
                self._emit_result(db_name, backup_file, "FAILED", f"Restore failed: {exc}", t0)
                return
        finally:
            try:
                conn.close()
            except pyodbc.Error:
                pass

        self.log_message.emit("INFO", f"Restore of '{db_name}' completed successfully.")
        self._emit_result(db_name, backup_file, "SUCCESS", "", t0)

    def _build_move_clauses(self, conn: pyodbc.Connection, backup_file: str) -> List[str]:
        cursor = conn.cursor()
        cursor.execute("RESTORE FILELISTONLY FROM DISK = ?", (backup_file,))
        file_rows = cursor.fetchall()

        data_path = self._get_server_default_path(conn, "InstanceDefaultDataPath")
        log_path = self._get_server_default_path(conn, "InstanceDefaultLogPath")

        clauses = []
        for row in file_rows:
            logical_name = row.LogicalName
            file_type = getattr(row, "Type", "D")
            base_dir = log_path if file_type == "L" else data_path
            extension = ".ldf" if file_type == "L" else ".mdf"
            target_name = f"{self._options.target_database}_{logical_name}{extension}"
            target_path = os.path.join(base_dir, target_name)
            safe_logical = logical_name.replace("'", "''")
            safe_path = target_path.replace("'", "''")
            clauses.append(f"MOVE N'{safe_logical}' TO N'{safe_path}'")
        return clauses

    @staticmethod
    def _get_server_default_path(conn: pyodbc.Connection, property_name: str) -> str:
        cursor = conn.cursor()
        cursor.execute(f"SELECT CAST(SERVERPROPERTY('{property_name}') AS NVARCHAR(4000)) AS p")
        row = cursor.fetchone()
        path = row.p if row and row.p else "C:\\"
        return path

    def _build_restore_sql(self, db_name: str, backup_file: str, move_clauses: List[str]) -> str:
        quoted_db = quote_identifier(db_name)
        safe_path = backup_file.replace("'", "''")
        options = ["STATS = 5"]
        if self._options.overwrite_existing:
            options.append("REPLACE")
        options.extend(move_clauses)
        options_sql = ", ".join(options)
        return f"RESTORE DATABASE {quoted_db} FROM DISK = N'{safe_path}' WITH {options_sql}"

    def _poll_progress(self, spid: int, stop_event: threading.Event) -> None:
        try:
            monitor_conn = self._connection.new_admin_connection()
        except Exception:  # pylint: disable=broad-except
            return

        start = time.monotonic()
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
                    self.progress_changed.emit(pct)

                    elapsed = time.monotonic() - start
                    remaining = (elapsed / (pct / 100.0) - elapsed) if pct > 1 else 0
                    self.time_update.emit(self._format_duration(elapsed), self._format_duration(remaining))
                except Exception:  # pylint: disable=broad-except
                    break
                stop_event.wait(self.POLL_INTERVAL_SECONDS)
        finally:
            try:
                monitor_conn.close()
            except pyodbc.Error:
                pass

    @staticmethod
    def _format_duration(seconds: float) -> str:
        seconds = max(0, int(seconds))
        hours, rem = divmod(seconds, 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _emit_result(self, db_name: str, backup_file: str, status: str, message: str, t0: float) -> None:
        if status != "SUCCESS":
            self._logger.error("Restore failed for '%s': %s", db_name, message)
        result = RestoreResult(
            database=db_name,
            backup_file=backup_file,
            status=status,
            message=message,
            duration_seconds=round(time.monotonic() - t0, 2),
        )
        self.finished_restore.emit(asdict(result))

    @staticmethod
    def _friendly_restore_error(exc: pyodbc.Error) -> str:
        message = str(exc)
        if "exclusive access" in message.lower():
            return "Restore failed: the target database is in use by other connections."
        if "already exists" in message.lower():
            return "Restore failed: a database with this name already exists. Enable 'Overwrite Existing' to replace it."
        return f"Restore error: {message}"
