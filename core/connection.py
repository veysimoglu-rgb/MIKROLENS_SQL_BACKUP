"""
SQL Server connectivity layer for MIKROLENS SQL BACKUP.

Wraps pyodbc to provide a simple, safe API for connecting to a SQL Server
instance, listing databases with metadata, and executing backup/restore
T-SQL statements. All user-supplied values are passed through parameterized
queries or validated/escaped identifiers to prevent SQL injection.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import List, Optional

import pyodbc

from core.logger import get_logger

SYSTEM_DATABASES = {"master", "model", "msdb", "tempdb"}

# Preferred ODBC drivers in order of preference (newest first).
_PREFERRED_DRIVERS = [
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 13 for SQL Server",
    "SQL Server Native Client 11.0",
    "SQL Server",
]

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_\-\$ \[\]\.]+$")


class ConnectionError_(Exception):
    """Raised when a SQL Server connection cannot be established."""


@dataclass
class ConnectionConfig:
    server: str
    instance: str = ""
    auth_type: str = "windows"  # "windows" or "sql"
    username: str = ""
    password: str = ""
    connect_timeout: int = 8

    @property
    def full_server(self) -> str:
        if self.instance:
            return f"{self.server}\\{self.instance}"
        return self.server


@dataclass
class DatabaseInfo:
    name: str
    size_mb: float
    recovery_model: str
    is_system: bool
    status: str = "ONLINE"
    owner: str = ""


def get_available_driver() -> Optional[str]:
    """Return the best available installed ODBC SQL Server driver name."""
    installed = set(pyodbc.drivers())
    for driver in _PREFERRED_DRIVERS:
        if driver in installed:
            return driver
    return None


def is_valid_identifier(name: str) -> bool:
    """Validate a SQL Server object identifier (database name) is safe to embed in T-SQL.

    Used only for identifiers that must be embedded directly (pyodbc/T-SQL does
    not support parameterized database names in USE/BACKUP statements). All
    other values must use parameterized queries instead.
    """
    if not name or len(name) > 128:
        return False
    return bool(_IDENTIFIER_RE.match(name))


def quote_identifier(name: str) -> str:
    """Bracket-quote a validated SQL Server identifier, escaping embedded brackets."""
    if not is_valid_identifier(name):
        raise ValueError(f"Invalid or unsafe database identifier: {name!r}")
    return "[" + name.replace("]", "]]") + "]"


class SqlServerConnection:
    """Manages a single SQL Server connection and related metadata queries.

    Instances are shared between the UI thread and background QThreads
    (connect / refresh workers), so all access to the underlying pyodbc
    connection and config is serialized behind `_lock`. Long-running
    operations (backup/restore) never use the shared connection directly;
    they call `new_admin_connection()` to obtain an independent handle,
    since pyodbc connections/cursors are not safe to use concurrently
    from multiple threads.
    """

    def __init__(self):
        self._conn: Optional[pyodbc.Connection] = None
        self._config: Optional[ConnectionConfig] = None
        self._connected: bool = False
        self._driver_name: Optional[str] = None
        self._logger = get_logger()
        self._lock = threading.RLock()

    @property
    def driver_name(self) -> Optional[str]:
        """The ODBC driver name that was used for the current connection
        (e.g. "ODBC Driver 18 for SQL Server"), chosen automatically by
        `get_available_driver()`'s newest-first preference order."""
        with self._lock:
            return self._driver_name

    @property
    def is_connected(self) -> bool:
        """Fast, non-blocking check of the last-known connection state.

        This intentionally does not perform a live round-trip to the server
        (that would block whichever thread calls it, including the UI
        thread) and does not touch the shared connection object, avoiding
        contention with any in-flight background query.
        """
        with self._lock:
            return self._connected

    @property
    def config(self) -> Optional[ConnectionConfig]:
        with self._lock:
            return self._config

    def connect(self, config: ConnectionConfig) -> None:
        """Open a connection to the given SQL Server instance.

        Raises ConnectionError_ with a user-friendly message on failure.
        """
        driver = get_available_driver()
        if driver is None:
            raise ConnectionError_(
                "No SQL Server ODBC driver is installed. Please install the "
                "'ODBC Driver 17 (or newer) for SQL Server' and try again."
            )

        conn_str_parts = [
            f"DRIVER={{{driver}}}",
            f"SERVER={config.full_server}",
            "TrustServerCertificate=yes",
            f"Connection Timeout={config.connect_timeout}",
        ]

        if config.auth_type == "windows":
            conn_str_parts.append("Trusted_Connection=yes")
        else:
            conn_str_parts.append(f"UID={config.username}")
            conn_str_parts.append(f"PWD={config.password}")

        conn_str = ";".join(conn_str_parts) + ";"

        try:
            new_conn = pyodbc.connect(conn_str, autocommit=True, timeout=config.connect_timeout)
        except pyodbc.Error as exc:
            with self._lock:
                self._conn = None
                self._config = None
                self._connected = False
                self._driver_name = None
            self._logger.error("Connection failed to '%s': %s", config.full_server, exc)
            raise ConnectionError_(self._friendly_connection_error(exc)) from exc

        with self._lock:
            old_conn = self._conn
            self._conn = new_conn
            self._config = config
            self._connected = True
            self._driver_name = driver
        if old_conn is not None:
            try:
                old_conn.close()
            except pyodbc.Error:
                pass
        self._logger.info(
            "Connected to SQL Server '%s' (auth=%s, driver=%s).", config.full_server, config.auth_type, driver
        )

    def disconnect(self) -> None:
        with self._lock:
            conn = self._conn
            server_name = self._config.full_server if self._config else "unknown"
            self._conn = None
            self._config = None
            self._connected = False
            self._driver_name = None

        if conn is not None:
            try:
                conn.close()
            except pyodbc.Error:
                pass
            self._logger.info("Disconnected from SQL Server '%s'.", server_name)

    def list_databases(self, exclude_system: bool = False) -> List[DatabaseInfo]:
        """Return all databases visible to the current connection, with size and recovery model."""
        query = """
            SELECT
                d.name AS db_name,
                d.recovery_model_desc,
                d.state_desc,
                ISNULL(SUSER_SNAME(d.owner_sid), '') AS db_owner,
                ISNULL(mf.size_mb, 0) AS size_mb
            FROM sys.databases d
            OUTER APPLY (
                SELECT SUM(size) * 8.0 / 1024 AS size_mb
                FROM sys.master_files mf
                WHERE mf.database_id = d.database_id
            ) mf
            ORDER BY d.name;
        """
        results: List[DatabaseInfo] = []
        with self._lock:
            if not self._conn:
                raise ConnectionError_("Not connected to a SQL Server instance.")
            try:
                cursor = self._conn.cursor()
                cursor.execute(query)
                for row in cursor.fetchall():
                    name = row.db_name
                    is_system = name.lower() in SYSTEM_DATABASES
                    if exclude_system and is_system:
                        continue
                    results.append(
                        DatabaseInfo(
                            name=name,
                            size_mb=round(float(row.size_mb or 0), 2),
                            recovery_model=row.recovery_model_desc,
                            is_system=is_system,
                            status=row.state_desc,
                            owner=row.db_owner or "",
                        )
                    )
                cursor.close()
            except pyodbc.Error as exc:
                self._logger.error("Failed to list databases: %s", exc)
                raise ConnectionError_(f"Failed to retrieve database list: {exc}") from exc
        return results

    def new_admin_connection(self) -> pyodbc.Connection:
        """Return a fresh raw connection using the stored config, for long-running ops on a worker thread.

        pyodbc connections are not safe to share across threads; backup/restore
        operations run on a worker thread and need their own connection handle.
        The caller owns the returned connection and is responsible for closing it.
        """
        with self._lock:
            config = self._config
        if not config:
            raise ConnectionError_("Not connected to a SQL Server instance.")

        driver = get_available_driver()
        if driver is None:
            raise ConnectionError_("No SQL Server ODBC driver is installed.")

        conn_str_parts = [
            f"DRIVER={{{driver}}}",
            f"SERVER={config.full_server}",
            "TrustServerCertificate=yes",
            "Connection Timeout=8",
        ]
        if config.auth_type == "windows":
            conn_str_parts.append("Trusted_Connection=yes")
        else:
            conn_str_parts.append(f"UID={config.username}")
            conn_str_parts.append(f"PWD={config.password}")

        conn_str = ";".join(conn_str_parts) + ";"
        return pyodbc.connect(conn_str, autocommit=True, timeout=8)

    @staticmethod
    def _friendly_connection_error(exc: pyodbc.Error) -> str:
        message = str(exc)
        if "Login failed" in message:
            return "Login failed. Please check your username and password."
        if "timeout" in message.lower():
            return "Connection timed out. Please check the server name and network connectivity."
        if "does not exist" in message.lower() or "not accessible" in message.lower() or "SQLSTATE" in message:
            return "Could not reach the SQL Server instance. Please verify the server/instance name."
        return f"Connection failed: {message}"
