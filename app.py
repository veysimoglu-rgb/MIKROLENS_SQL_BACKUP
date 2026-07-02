"""
MIKROLENS SQL BACKUP - application entry point.

Boots logging and configuration, installs a global exception hook so the
application never crashes silently, applies the dark theme, and launches
the main window.
"""

from __future__ import annotations

import os
import sys
import threading
import traceback

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from core.i18n import init_translations
from core.logger import get_logger, log_exception
from core.settings import AppSettings
from ui.main_window import MainWindow
from ui.theme import generate_stylesheet

APP_ORG = "Mikrolens"
APP_NAME = "MIKROLENS SQL BACKUP"


def _resolve_base_path() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.abspath(os.path.dirname(__file__))


def _resolve_bundled_resource_dir(name: str, base_path: str) -> str:
    """Locate a read-only, PyInstaller-bundled resource folder (e.g.
    "languages"). PyInstaller onefile builds extract `datas` into a
    temporary directory (`sys._MEIPASS`), which is NOT the same folder as
    the portable EXE itself (`base_path`, used for mutable data like
    config/logs) - so bundled resources must be looked up there first when
    frozen. Falls back to `base_path` and the source tree for dev mode.
    """
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, name))
    candidates.append(os.path.join(base_path, name))
    candidates.append(os.path.join(os.path.abspath(os.path.dirname(__file__)), name))
    for candidate in candidates:
        if os.path.isdir(candidate):
            return candidate
    return candidates[-1]


def _install_exception_hook(app: QApplication) -> None:
    """Route all unhandled exceptions to the log file and a friendly dialog
    instead of letting the application crash."""

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        log_exception(exc_value, context="Unhandled")
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        get_logger().error(formatted)

        try:
            QMessageBox.critical(
                None,
                "Unexpected Error",
                "An unexpected error occurred and has been logged.\n\n"
                f"{exc_value}\n\n"
                "The application will continue running, but some features may be unstable.",
            )
        except Exception:  # pylint: disable=broad-except
            pass

    sys.excepthook = handle_exception


def _install_qt_translator(app: QApplication, language: str) -> None:
    """Load Qt's own bundled translation for built-in dialog buttons/strings
    (Yes/No/OK/Cancel, etc.) so standard QMessageBox buttons are localized
    too, not just our own UI text. English needs no translator (it's Qt's
    built-in default). Keeps the QTranslator alive as an attribute on the
    QApplication instance, since Qt requires it to stay alive while installed.
    """
    if language == "en":
        return
    translations_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    translator = QTranslator(app)
    if translator.load(QLocale(language), "qtbase", "_", translations_path):
        app.installTranslator(translator)
        app._mikrolens_qt_translator = translator  # keep a reference alive
    else:
        get_logger().warning("Qt base translation for '%s' not found; built-in dialog buttons stay in English.", language)


def _install_thread_exception_hook() -> None:
    """Safety net for the plain threading.Thread workers used internally for
    progress polling (core/backup_engine.py, core/restore_engine.py): log any
    exception that escapes them instead of letting it vanish to stderr.
    sys.excepthook only covers the main thread, so this is handled separately.
    """

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        log_exception(args.exc_value, context=f"Thread:{args.thread.name if args.thread else 'unknown'}")

    threading.excepthook = handle_thread_exception


def main() -> int:
    base_path = _resolve_base_path()

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)

    icon_path = os.path.join(base_path, "assets", "icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    settings = AppSettings(config_path=os.path.join(base_path, "config", "config.json"))
    appearance = settings.get_section("application")
    app.setStyleSheet(generate_stylesheet(
        accent_color=appearance.get("accent_color", "#0094FF"),
        font_scale=float(appearance.get("font_scale", 1.0)),
    ))

    language = appearance.get("language", "en")
    init_translations(_resolve_bundled_resource_dir("languages", base_path), language)
    _install_qt_translator(app, language)

    log_folder = settings.resolve_path(settings.get_section("logging").get("log_folder", "logs"))
    logger = get_logger(log_folder=log_folder, level=settings.get_section("logging").get("level", "INFO"))
    logger.info("=" * 60)
    logger.info("%s starting up.", APP_NAME)

    _install_exception_hook(app)
    _install_thread_exception_hook()

    try:
        window = MainWindow(settings)
        if os.path.exists(icon_path):
            window.setWindowIcon(QIcon(icon_path))
        window.show()
    except Exception as exc:  # pylint: disable=broad-except
        log_exception(exc, context="Startup")
        QMessageBox.critical(None, "Startup Error", f"MIKROLENS SQL BACKUP failed to start:\n\n{exc}")
        return 1

    exit_code = app.exec()
    logger.info("%s shutting down (exit code %s).", APP_NAME, exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
