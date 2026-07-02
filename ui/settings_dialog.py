"""
Application settings dialog, organized into categories: General, Backup,
Restore, Logging, Appearance, and Advanced. All user-visible text is
looked up through core.i18n.t(); changing the language itself only takes
effect after restarting the application (see _on_save).
"""

from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.connection import get_available_driver
from core.i18n import current_language, t
from core.settings import AppSettings
from ui.icons import icon
from ui.theme import MARGIN_OUTER, SPACING_MIN, SPACING_PREFERRED

_ACCENT_PRESETS_KEYS = [
    ("settings.accent_blue", "#0094FF"),
    ("settings.accent_teal", "#00B894"),
    ("settings.accent_purple", "#8E44AD"),
    ("settings.accent_orange", "#E67E22"),
    ("settings.accent_red", "#E74C3C"),
]


class SettingsDialog(QDialog):
    """Modal dialog for editing persisted application settings, by category."""

    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._initial_language = current_language()
        self.setWindowTitle(t("settings.window_title"))
        self.setMinimumWidth(560)
        self.setMinimumHeight(480)
        self._build_ui()
        self._load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER)
        layout.setSpacing(SPACING_PREFERRED)

        self.category_tabs = QTabWidget()
        self.category_tabs.addTab(self._build_general_tab(), t("settings.tab_general"))
        self.category_tabs.addTab(self._build_backup_tab(), t("settings.tab_backup"))
        self.category_tabs.addTab(self._build_restore_tab(), t("settings.tab_restore"))
        self.category_tabs.addTab(self._build_logging_tab(), t("settings.tab_logging"))
        self.category_tabs.addTab(self._build_appearance_tab(), t("settings.tab_appearance"))
        self.category_tabs.addTab(self._build_advanced_tab(), t("settings.tab_advanced"))
        layout.addWidget(self.category_tabs)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _tab(self) -> tuple:
        widget = QWidget()
        form = QFormLayout(widget)
        form.setContentsMargins(SPACING_PREFERRED, SPACING_PREFERRED, SPACING_PREFERRED, SPACING_PREFERRED)
        form.setSpacing(SPACING_MIN)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        return widget, form

    # ------------------------------------------------------------------
    # General
    # ------------------------------------------------------------------
    def _build_general_tab(self) -> QWidget:
        widget, form = self._tab()

        self.language_combo = QComboBox()
        # Each language's name is shown in its own native form, regardless of
        # the current UI language - this is standard practice for language
        # pickers (a Turkish speaker looks for "Türkçe", not a translation of it).
        self.language_combo.addItem("English", "en")
        self.language_combo.addItem("Türkçe", "tr")
        form.addRow(t("settings.general_language"), self.language_combo)

        self.check_updates_checkbox = QCheckBox(t("settings.general_updates_checkbox"))
        form.addRow(t("settings.general_updates"), self.check_updates_checkbox)

        self.start_with_windows_checkbox = QCheckBox(t("settings.general_startup_checkbox"))
        self.start_with_windows_checkbox.setEnabled(False)
        form.addRow(t("settings.general_startup"), self.start_with_windows_checkbox)

        return widget

    # ------------------------------------------------------------------
    # Backup
    # ------------------------------------------------------------------
    def _build_backup_tab(self) -> QWidget:
        widget, form = self._tab()

        self.backup_folder_edit = QLineEdit()
        form.addRow(t("settings.backup_folder_label"), self._folder_row(self.backup_folder_edit))

        self.retention_checkbox = QCheckBox(t("settings.retention_checkbox"))
        form.addRow(t("settings.retention_label"), self.retention_checkbox)

        self.retention_days_spin = QSpinBox()
        self.retention_days_spin.setRange(1, 3650)
        self.retention_days_spin.setSuffix(t("settings.retention_suffix"))
        form.addRow(t("settings.retention_period_label"), self.retention_days_spin)

        return widget

    # ------------------------------------------------------------------
    # Restore
    # ------------------------------------------------------------------
    def _build_restore_tab(self) -> QWidget:
        widget, form = self._tab()

        self.show_info_preview_checkbox = QCheckBox(t("settings.restore_preview_checkbox"))
        self.show_info_preview_checkbox.setToolTip(t("settings.restore_preview_tooltip"))
        form.addRow(t("settings.restore_preview_label"), self.show_info_preview_checkbox)

        return widget

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    def _build_logging_tab(self) -> QWidget:
        widget, form = self._tab()

        self.log_folder_edit = QLineEdit()
        form.addRow(t("settings.logging_folder_label"), self._folder_row(self.log_folder_edit))

        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        self.log_level_combo.setToolTip(t("settings.logging_level_tooltip"))
        form.addRow(t("settings.logging_level_label"), self.log_level_combo)

        return widget

    # ------------------------------------------------------------------
    # Appearance
    # ------------------------------------------------------------------
    def _build_appearance_tab(self) -> QWidget:
        widget, form = self._tab()

        self.theme_combo = QComboBox()
        self.theme_combo.addItems([t("settings.appearance_theme_dark"), t("settings.appearance_theme_light")])
        form.addRow(t("settings.appearance_theme_label"), self.theme_combo)

        self.accent_combo = QComboBox()
        for key, hex_value in _ACCENT_PRESETS_KEYS:
            self.accent_combo.addItem(t(key), hex_value)
        form.addRow(t("settings.appearance_accent_label"), self.accent_combo)

        self.font_scale_spin = QDoubleSpinBox()
        self.font_scale_spin.setRange(0.8, 1.5)
        self.font_scale_spin.setSingleStep(0.1)
        self.font_scale_spin.setSuffix("x")
        form.addRow(t("settings.appearance_font_scale_label"), self.font_scale_spin)

        note = QLabel(t("settings.appearance_note"))
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        form.addRow("", note)

        return widget

    # ------------------------------------------------------------------
    # Advanced
    # ------------------------------------------------------------------
    def _build_advanced_tab(self) -> QWidget:
        widget, form = self._tab()

        driver = get_available_driver() or t("settings.advanced_driver_none")
        driver_label = QLabel(driver)
        driver_label.setProperty("role", "metricValue")
        form.addRow(t("settings.advanced_driver_label"), driver_label)

        diagnostics_button = QPushButton(icon("details"), t("settings.advanced_diagnostics_button"))
        diagnostics_button.clicked.connect(self._on_run_diagnostics)
        form.addRow(t("settings.advanced_diagnostics_label"), diagnostics_button)

        open_config_button = QPushButton(icon("folder"), t("settings.advanced_config_button"))
        open_config_button.clicked.connect(self._on_open_config_folder)
        form.addRow(t("settings.advanced_config_label"), open_config_button)

        return widget

    def _on_run_diagnostics(self) -> None:
        driver = get_available_driver()
        backup_folder = self._settings.resolve_path(self.backup_folder_edit.text().strip() or "backups")
        results = []
        results.append(
            t("settings.diagnostics_driver_ok", driver=driver) if driver else t("settings.diagnostics_driver_missing")
        )
        try:
            os.makedirs(backup_folder, exist_ok=True)
            probe = os.path.join(backup_folder, ".write_test")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            results.append(t("settings.diagnostics_folder_ok", folder=backup_folder))
        except OSError as exc:
            results.append(t("settings.diagnostics_folder_bad", error=exc))
        QMessageBox.information(self, t("settings.diagnostics_result_title"), "\n".join(results))

    def _on_open_config_folder(self) -> None:
        config_dir = os.path.dirname(self._settings.config_path)
        if os.path.isdir(config_dir):
            if sys.platform == "win32":
                os.startfile(config_dir)  # nosec - trusted local application path
        else:
            QMessageBox.warning(self, t("settings.config_folder_not_found_title"),
                                 t("settings.config_folder_not_found_body", folder=config_dir))

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------
    def _folder_row(self, edit: QLineEdit) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(SPACING_MIN)
        browse_button = QPushButton(icon("folder"), t("settings.browse_button"))
        browse_button.clicked.connect(lambda: self._browse_folder(edit))
        row.addWidget(edit, 1)
        row.addWidget(browse_button)
        return row

    def _browse_folder(self, edit: QLineEdit) -> None:
        start_dir = self._settings.resolve_path(edit.text().strip() or ".")
        folder = QFileDialog.getExistingDirectory(self, t("settings.select_folder_title"), start_dir)
        if folder:
            edit.setText(folder)

    def _load_settings(self) -> None:
        backup = self._settings.get_section("backup")
        restore = self._settings.get_section("restore")
        logging_section = self._settings.get_section("logging")
        retention = self._settings.get_section("retention")
        application = self._settings.get_section("application")

        # Show the raw configured value (which may be a relative path like
        # "backups") rather than pre-resolving to absolute, so saving these
        # fields back unchanged doesn't silently convert a portable relative
        # default into a machine-specific absolute path.
        self.backup_folder_edit.setText(backup.get("destination_folder", "backups"))
        self.log_folder_edit.setText(logging_section.get("log_folder", "logs"))
        self.retention_checkbox.setChecked(retention.get("enabled", False))
        self.retention_days_spin.setValue(int(retention.get("days", 30)))
        self.show_info_preview_checkbox.setChecked(restore.get("show_info_preview", True))
        self.log_level_combo.setCurrentText(logging_section.get("level", "INFO"))

        language = application.get("language", "en")
        index = self.language_combo.findData(language)
        self.language_combo.setCurrentIndex(index if index >= 0 else 0)
        self.check_updates_checkbox.setChecked(application.get("check_updates", True))
        self.start_with_windows_checkbox.setChecked(application.get("start_with_windows", False))

        configured_accent = str(application.get("accent_color", "#0094FF")).upper()
        accent_index = self.accent_combo.findData(configured_accent)
        if accent_index < 0:
            # Case-insensitive fallback lookup.
            for i in range(self.accent_combo.count()):
                if str(self.accent_combo.itemData(i)).upper() == configured_accent:
                    accent_index = i
                    break
        self.accent_combo.setCurrentIndex(accent_index if accent_index >= 0 else 0)
        self.font_scale_spin.setValue(float(application.get("font_scale", 1.0)))

    def _on_save(self) -> None:
        self._settings.set_section("backup", {
            "destination_folder": self.backup_folder_edit.text().strip(),
        })
        self._settings.set_section("restore", {
            "show_info_preview": self.show_info_preview_checkbox.isChecked(),
        })
        self._settings.set_section("logging", {
            "log_folder": self.log_folder_edit.text().strip(),
            "level": self.log_level_combo.currentText(),
        })
        self._settings.set_section("retention", {
            "enabled": self.retention_checkbox.isChecked(),
            "days": self.retention_days_spin.value(),
        })
        new_language = self.language_combo.currentData()
        self._settings.set_section("application", {
            "language": new_language,
            "theme": "dark",
            "accent_color": self.accent_combo.currentData(),
            "font_scale": self.font_scale_spin.value(),
            "check_updates": self.check_updates_checkbox.isChecked(),
            "start_with_windows": self.start_with_windows_checkbox.isChecked(),
        })
        self._settings.save()

        if new_language != self._initial_language:
            QMessageBox.information(self, t("settings.language_restart_title"), t("settings.language_restart_note"))

        self.accept()
