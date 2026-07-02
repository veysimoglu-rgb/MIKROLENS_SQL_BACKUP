"""
SQL Server discovery for MIKROLENS SQL BACKUP.

Broadcasts a SQL Server Browser service discovery request (UDP port 1434,
the standard protocol used by SSMS/Azure Data Studio's "server browser") and
parses the responses to find local and network SQL Server instances
(Express, Developer, Standard editions all respond identically). Runs on a
QThread, following the same background-worker pattern already used by
core.backup_engine / core.restore_engine, so discovery never blocks the UI.
"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import List

from PySide6.QtCore import QThread, Signal

from core.logger import get_logger

_BROWSER_PORT = 1434
_DISCOVERY_REQUEST = b"\x02"


@dataclass
class DiscoveredServer:
    server_name: str
    instance_name: str
    version: str = ""
    tcp_port: str = ""

    @property
    def full_name(self) -> str:
        if self.instance_name and self.instance_name.upper() != "MSSQLSERVER":
            return f"{self.server_name}\\{self.instance_name}"
        return self.server_name


def _parse_response(data: bytes, source_ip: str) -> List[DiscoveredServer]:
    """Parse a SQL Server Browser UDP response payload into DiscoveredServer entries."""
    if not data or data[0] != 0x05:
        return []
    try:
        text = data[3:].decode("ascii", errors="ignore")
    except Exception:  # pylint: disable=broad-except
        return []

    entries: List[DiscoveredServer] = []
    for chunk in text.split(";;"):
        if not chunk:
            continue
        fields = chunk.split(";")
        info = {}
        for i in range(0, len(fields) - 1, 2):
            info[fields[i]] = fields[i + 1]
        if "ServerName" in info or "InstanceName" in info:
            entries.append(DiscoveredServer(
                server_name=info.get("ServerName", source_ip),
                instance_name=info.get("InstanceName", ""),
                version=info.get("Version", ""),
                tcp_port=info.get("tcp", ""),
            ))
    return entries


def discover_sql_servers(timeout: float = 2.5) -> List[DiscoveredServer]:
    """Broadcast a discovery request and collect responses for `timeout` seconds.

    Safe to call with no SQL Server Browser service running anywhere on the
    network - it will simply time out and return an empty list.
    """
    logger = get_logger()
    results: List[DiscoveredServer] = []
    seen = set()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(timeout)
        try:
            sock.sendto(_DISCOVERY_REQUEST, ("255.255.255.255", _BROWSER_PORT))
        except OSError as exc:
            logger.warning("SQL Server discovery broadcast failed: %s", exc)
            return results

        # Also try localhost directly in case broadcast is filtered by the
        # local firewall/network but a local SQL Server Browser is running.
        try:
            sock.sendto(_DISCOVERY_REQUEST, ("127.0.0.1", _BROWSER_PORT))
        except OSError:
            pass

        end_time = time.monotonic() + timeout
        while True:
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                break
            except OSError:
                break
            for server in _parse_response(data, addr[0]):
                key = (server.server_name, server.instance_name)
                if key not in seen:
                    seen.add(key)
                    results.append(server)
    finally:
        sock.close()

    logger.info("SQL Server discovery found %d instance(s).", len(results))
    return results


class DiscoveryWorker(QThread):
    """Runs discover_sql_servers() off the UI thread."""

    finished_discovery = Signal(list)

    def __init__(self, timeout: float = 2.5, parent=None):
        super().__init__(parent)
        self._timeout = timeout

    def run(self) -> None:
        try:
            servers = discover_sql_servers(self._timeout)
        except Exception as exc:  # pylint: disable=broad-except
            get_logger().error("SQL Server discovery failed: %s", exc)
            servers = []
        self.finished_discovery.emit(servers)
