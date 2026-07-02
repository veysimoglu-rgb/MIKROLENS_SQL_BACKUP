"""
Saved server connection profiles for MIKROLENS SQL BACKUP.

Lets users save unlimited SQL Server connection profiles (Quick Connect)
instead of re-typing server/instance/credentials every session. Reuses the
same Fernet-based CredentialCipher as core.settings so passwords are never
persisted in plain text, in either config.json or profiles.json.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from core.logger import get_logger
from core.settings import CredentialCipher


@dataclass
class ServerProfile:
    display_name: str
    server: str
    instance: str = ""
    auth_type: str = "windows"  # "windows" | "sql"
    username: str = ""
    password_encrypted: str = ""
    default_backup_folder: str = ""
    notes: str = ""
    profile_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ServerProfile":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


class ProfileStore:
    """Thread-safe JSON store for saved server connection profiles."""

    def __init__(self, path: str, cipher: CredentialCipher):
        self._path = path
        self._cipher = cipher
        self._lock = threading.RLock()
        self._logger = get_logger()

    def get_password(self, profile: ServerProfile) -> str:
        return self._cipher.decrypt(profile.password_encrypted)

    def set_password(self, profile: ServerProfile, plain_password: str) -> None:
        profile.password_encrypted = self._cipher.encrypt(plain_password)

    def _load_raw(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self._path):
            return []
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            self._logger.error("Failed to read profiles.json (%s); starting empty.", exc)
            return []

    def _save_raw(self, records: List[Dict[str, Any]]) -> None:
        profile_dir = os.path.dirname(self._path)
        if profile_dir:
            os.makedirs(profile_dir, exist_ok=True)
        tmp_path = self._path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(records, fh, indent=4, ensure_ascii=False)
        os.replace(tmp_path, self._path)

    def get_all(self) -> List[ServerProfile]:
        with self._lock:
            records = self._load_raw()
            profiles = [ServerProfile.from_dict(r) for r in records]
            profiles.sort(key=lambda p: p.display_name.lower())
            return profiles

    def get(self, profile_id: str) -> Optional[ServerProfile]:
        for profile in self.get_all():
            if profile.profile_id == profile_id:
                return profile
        return None

    def save(self, profile: ServerProfile) -> None:
        """Insert a new profile, or update an existing one with the same profile_id."""
        with self._lock:
            records = self._load_raw()
            for i, record in enumerate(records):
                if record.get("profile_id") == profile.profile_id:
                    records[i] = profile.to_dict()
                    self._save_raw(records)
                    return
            records.append(profile.to_dict())
            self._save_raw(records)

    def delete(self, profile_id: str) -> bool:
        with self._lock:
            records = self._load_raw()
            new_records = [r for r in records if r.get("profile_id") != profile_id]
            if len(new_records) == len(records):
                return False
            self._save_raw(new_records)
            return True

    def duplicate(self, profile_id: str) -> Optional[ServerProfile]:
        original = self.get(profile_id)
        if original is None:
            return None
        copy_profile = copy.deepcopy(original)
        copy_profile.profile_id = uuid.uuid4().hex
        copy_profile.display_name = f"{original.display_name} (Copy)"
        self.save(copy_profile)
        return copy_profile

    def export_to_file(self, export_path: str, profile_ids: Optional[List[str]] = None) -> int:
        """Export profiles to a JSON file. Passwords are exported encrypted
        (with this machine's key), matching the "never store passwords in
        plain text" requirement even for exported profile files."""
        profiles = self.get_all()
        if profile_ids is not None:
            wanted = set(profile_ids)
            profiles = [p for p in profiles if p.profile_id in wanted]
        with open(export_path, "w", encoding="utf-8") as fh:
            json.dump([p.to_dict() for p in profiles], fh, indent=4, ensure_ascii=False)
        return len(profiles)

    def import_from_file(self, import_path: str) -> int:
        """Import profiles from a previously exported JSON file. Encrypted
        passwords are only usable if imported on the same machine (same
        secret.key); otherwise they are cleared so no garbage password is
        silently used."""
        with open(import_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, list):
            raise ValueError("Invalid profile file format.")

        imported = 0
        with self._lock:
            for record in data:
                try:
                    profile = ServerProfile.from_dict(record)
                except TypeError:
                    continue
                if profile.password_encrypted and not self._cipher.decrypt(profile.password_encrypted):
                    profile.password_encrypted = ""
                profile.profile_id = uuid.uuid4().hex
                self.save(profile)
                imported += 1
        return imported
