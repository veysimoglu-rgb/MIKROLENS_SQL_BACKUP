"""
Application configuration management for MIKROLENS SQL BACKUP.

Handles loading/saving of config.json, provides typed accessors for the
various configuration sections, and encrypts stored SQL credentials using
a locally generated Fernet key so passwords are never persisted in plain
text.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken

from core.logger import get_logger

DEFAULT_CONFIG: Dict[str, Any] = {
    "connection": {
        "server": "localhost",
        "instance": "",
        "auth_type": "windows",
        "username": "",
        "password_encrypted": "",
        "remember_credentials": False,
    },
    "backup": {
        "destination_folder": "backups",
        "name_pattern": "{database}_{date}_{time}.bak",
        "compression": True,
        "verify_backup": True,
        "overwrite_existing": False,
        "auto_create_folder": True,
        "create_zip": False,
        "encrypt_zip": False,
        "exclude_system_databases": True,
    },
    "restore": {
        "show_info_preview": True,
    },
    "logging": {
        "log_folder": "logs",
        "level": "INFO",
    },
    "retention": {
        "enabled": False,
        "days": 30,
    },
    "application": {
        "language": "en",
        "theme": "dark",
        "accent_color": "#0094FF",
        "font_scale": 1.0,
        "check_updates": True,
        "start_with_windows": False,
    },
}


def resolve_base_path() -> str:
    """Return the directory containing the running application (frozen-safe)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge `override` on top of `base`, returning a new dict."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class CredentialCipher:
    """Encrypts/decrypts SQL credentials using a locally-stored Fernet key.

    The key file is generated on first use and stored alongside the config.
    This keeps passwords out of plain text in config.json; it is not a
    substitute for OS-level secret storage but satisfies the requirement
    that credentials are never persisted unencrypted.
    """

    def __init__(self, key_path: str):
        self._key_path = key_path
        self._fernet = Fernet(self._load_or_create_key())

    def _load_or_create_key(self) -> bytes:
        if os.path.exists(self._key_path):
            with open(self._key_path, "rb") as fh:
                return fh.read().strip()

        key = Fernet.generate_key()
        key_dir = os.path.dirname(self._key_path)
        if key_dir:
            os.makedirs(key_dir, exist_ok=True)
        with open(self._key_path, "wb") as fh:
            fh.write(key)
        try:
            os.chmod(self._key_path, 0o600)
        except OSError:
            pass
        return key

    def encrypt(self, plain_text: str) -> str:
        if not plain_text:
            return ""
        token = self._fernet.encrypt(plain_text.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt(self, cipher_text: str) -> str:
        if not cipher_text:
            return ""
        try:
            return self._fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
        except (InvalidToken, ValueError):
            get_logger().warning("Failed to decrypt stored credential; ignoring value.")
            return ""


class AppSettings:
    """Loads, holds, and persists application configuration.

    Thread-safe for basic get/set/save usage from worker threads.
    """

    def __init__(self, config_path: Optional[str] = None):
        base_path = resolve_base_path()
        self._config_path = config_path or os.path.join(base_path, "config", "config.json")
        self._key_path = os.path.join(base_path, "config", "secret.key")
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = {}
        self.cipher = CredentialCipher(self._key_path)
        self.load()

    @property
    def config_path(self) -> str:
        return self._config_path

    def load(self) -> None:
        with self._lock:
            if os.path.exists(self._config_path):
                try:
                    with open(self._config_path, "r", encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    self._data = _deep_merge(DEFAULT_CONFIG, loaded)
                except (json.JSONDecodeError, OSError) as exc:
                    get_logger().error("Failed to read config.json (%s); using defaults.", exc)
                    self._data = copy.deepcopy(DEFAULT_CONFIG)
            else:
                self._data = copy.deepcopy(DEFAULT_CONFIG)
                self.save()

    def save(self) -> None:
        with self._lock:
            config_dir = os.path.dirname(self._config_path)
            if config_dir:
                os.makedirs(config_dir, exist_ok=True)
            tmp_path = self._config_path + ".tmp"
            try:
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    json.dump(self._data, fh, indent=4, ensure_ascii=False)
                os.replace(tmp_path, self._config_path)
            except OSError as exc:
                get_logger().error("Failed to save config.json: %s", exc)

    def get(self, section: str, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(section, {}).get(key, default)

    def get_section(self, section: str) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data.get(section, {}))

    def set(self, section: str, key: str, value: Any) -> None:
        with self._lock:
            self._data.setdefault(section, {})[key] = value

    def set_section(self, section: str, values: Dict[str, Any]) -> None:
        with self._lock:
            self._data.setdefault(section, {}).update(values)

    def resolve_path(self, relative_or_absolute: str) -> str:
        """Resolve a configured folder path relative to the app base path."""
        if os.path.isabs(relative_or_absolute):
            return relative_or_absolute
        return os.path.join(resolve_base_path(), relative_or_absolute)

    def get_encrypted_password(self) -> str:
        return self.cipher.decrypt(self.get("connection", "password_encrypted", ""))

    def set_encrypted_password(self, plain_password: str) -> None:
        self.set("connection", "password_encrypted", self.cipher.encrypt(plain_password))
