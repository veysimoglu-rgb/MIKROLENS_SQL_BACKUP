"""
About dialog: application branding, version/build details, and
copyright/support information. All user-visible text is looked up
through core.i18n.t().
"""

from __future__ import annotations

import os
import platform

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QFrame, QLabel, QVBoxLayout

from core.i18n import t
from ui.theme import MARGIN_OUTER, SPACING_MIN

APP_NAME = "MIKROLENS SQL BACKUP"
APP_VERSION = "1.1.0"
BUILD_NUMBER = "2026.07.02"
COMPANY_NAME = "Mikrolens Bilişim & Güvenlik Sistemleri"
COPYRIGHT_TEXT = "© 2026 Mikrolens"
# Intentionally left unset: this project has no confirmed official website
# or support address to publish. The dialog shows "Not configured" (localized)
# until real values exist here.
WEBSITE_URL = ""
SUPPORT_EMAIL = ""


class AboutDialog(QDialog):
    """Modal dialog showing app branding, version/build, and support info."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("about.window_title", app_name=APP_NAME))
        self.setFixedWidth(440)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER, MARGIN_OUTER)
        layout.setSpacing(SPACING_MIN)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "logo.png")
        if os.path.exists(logo_path):
            logo_label = QLabel()
            pixmap = QPixmap(logo_path)
            if not pixmap.isNull():
                logo_label.setPixmap(pixmap.scaledToWidth(96, Qt.TransformationMode.SmoothTransformation))
                logo_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                layout.addWidget(logo_label)

        title_label = QLabel(APP_NAME)
        title_label.setObjectName("HeaderTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

        company_label = QLabel(COMPANY_NAME)
        company_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        company_label.setWordWrap(True)
        layout.addWidget(company_label)

        copyright_label = QLabel(COPYRIGHT_TEXT)
        copyright_label.setProperty("role", "muted")
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(copyright_label)

        layout.addWidget(self._separator())

        description_label = QLabel(t("about.description"))
        description_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        description_label.setWordWrap(True)
        layout.addWidget(description_label)

        layout.addWidget(self._separator())

        details_form = QFormLayout()
        details_form.setSpacing(6)
        details_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        def _detail_value(text: str) -> QLabel:
            label = QLabel(text)
            label.setProperty("role", "muted")
            return label

        not_configured = t("about.not_configured")
        details_form.addRow(t("about.label_application"), _detail_value(APP_NAME))
        details_form.addRow(t("about.label_version"), _detail_value(APP_VERSION))
        details_form.addRow(t("about.label_build"), _detail_value(BUILD_NUMBER))
        details_form.addRow(t("about.label_python"), _detail_value(platform.python_version()))
        details_form.addRow(t("about.label_qt"), _detail_value(pyside_version))
        details_form.addRow(t("about.label_company"), _detail_value(COMPANY_NAME))
        details_form.addRow(t("about.label_website"), _detail_value(WEBSITE_URL or not_configured))
        details_form.addRow(t("about.label_support"), _detail_value(SUPPORT_EMAIL or not_configured))
        layout.addLayout(details_form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    @staticmethod
    def _separator() -> QFrame:
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("VDivider")
        separator.setFixedHeight(1)
        return separator
