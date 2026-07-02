"""
Centralized logging configuration for MIKROLENS SQL BACKUP.

Provides a singleton logger that writes daily rotating log files to the
configured log folder, alongside a console handler for development runs.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from typing import Optional

_LOGGER_NAME = "mikrolens"
_logger: Optional[logging.Logger] = None


def _resolve_base_path() -> str:
    """Return the directory containing the running application.

    Handles both normal script execution and PyInstaller onefile bundles,
    where `sys.executable` points at the extracted temp bootloader.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_logger(log_folder: Optional[str] = None, level: str = "INFO") -> logging.Logger:
    """Return the application-wide singleton logger, creating it on first use."""
    global _logger

    if _logger is not None:
        return _logger

    base_path = _resolve_base_path()
    folder = log_folder or os.path.join(base_path, "logs")

    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = os.path.join(base_path, "logs")
        os.makedirs(folder, exist_ok=True)

    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    if logger.handlers:
        _logger = logger
        return logger

    log_file = os.path.join(folder, f"mikrolens_{datetime.now().strftime('%Y%m%d')}.log")

    file_formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = TimedRotatingFileHandler(
        log_file, when="midnight", backupCount=90, encoding="utf-8", delay=True
    )
    file_handler.setFormatter(file_formatter)
    file_handler.setLevel(logging.DEBUG)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(file_formatter)
    console_handler.setLevel(logging.INFO)
    logger.addHandler(console_handler)

    _logger = logger
    _logger.info("Logger initialized. Log folder: %s", folder)
    return _logger


def log_exception(exc: BaseException, context: str = "") -> None:
    """Log an unhandled/handled exception with traceback, tagged with context."""
    logger = get_logger()
    prefix = f"[{context}] " if context else ""
    logger.error("%sUnhandled exception: %s", prefix, exc, exc_info=True)
