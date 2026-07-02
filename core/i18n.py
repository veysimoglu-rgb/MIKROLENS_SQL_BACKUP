"""
Localization (i18n) for MIKROLENS SQL BACKUP.

Loads flat key -> string translation tables from languages/<code>.json and
exposes a single `t(key, **kwargs)` lookup used throughout the UI layer.
English (`en`) is always loaded first as the fallback table, so a missing
key in another language degrades to English rather than showing a raw key
or crashing - the app must never show mixed/garbled text.

Switching languages fully live (re-flowing every already-constructed widget)
is out of scope for this version; changing the language in Settings persists
the choice and asks the user to restart, at which point the whole UI is
(re)built already-translated.
"""

from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict

from core.logger import get_logger

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = ["en", "tr"]
LANGUAGE_NAMES = {"en": "English", "tr": "Türkçe"}


class TranslationManager:
    """Loads and looks up translated strings for the active language."""

    def __init__(self):
        self._lock = threading.RLock()
        self._languages_dir = ""
        self._language = DEFAULT_LANGUAGE
        self._fallback: Dict[str, str] = {}
        self._active: Dict[str, str] = {}
        self._logger = get_logger()

    def init(self, languages_dir: str, language: str = DEFAULT_LANGUAGE) -> None:
        with self._lock:
            self._languages_dir = languages_dir
            self._fallback = self._load_file(DEFAULT_LANGUAGE)
            self.set_language(language)

    def set_language(self, language: str) -> None:
        language = language if language in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
        with self._lock:
            self._language = language
            if language == DEFAULT_LANGUAGE:
                self._active = self._fallback
            else:
                self._active = self._load_file(language)

    @property
    def language(self) -> str:
        with self._lock:
            return self._language

    def _load_file(self, language: str) -> Dict[str, str]:
        path = os.path.join(self._languages_dir, f"{language}.json")
        if not os.path.exists(path):
            if language != DEFAULT_LANGUAGE:
                self._logger.warning("Translation file not found: %s; falling back to English.", path)
            return {}
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError("Translation file must contain a flat JSON object.")
            return {str(k): str(v) for k, v in data.items()}
        except (json.JSONDecodeError, ValueError, OSError) as exc:
            self._logger.error("Failed to load translation file %s (%s); using English fallback.", path, exc)
            return {}

    def t(self, key: str, **kwargs: Any) -> str:
        """Translate `key` in the active language, formatting with `kwargs`
        if given. Falls back to English, then to the key itself, so the UI
        never shows a crash or a blank string for an unmapped/misspelled key."""
        with self._lock:
            text = self._active.get(key)
            if text is None:
                text = self._fallback.get(key, key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return text
        return text


_manager = TranslationManager()


def init_translations(languages_dir: str, language: str = DEFAULT_LANGUAGE) -> None:
    _manager.init(languages_dir, language)


def set_language(language: str) -> None:
    _manager.set_language(language)


def current_language() -> str:
    return _manager.language


def t(key: str, **kwargs: Any) -> str:
    return _manager.t(key, **kwargs)
