"""
Shared dark theme (colors, spacing constants, and QSS stylesheet) for
MIKROLENS SQL BACKUP. Centralizing these values keeps every page visually
consistent and makes future re-theming a one-file change.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
COLOR_BACKGROUND = "#1E1E1E"
COLOR_PANEL = "#2B2B2B"
COLOR_PANEL_LIGHT = "#333333"
COLOR_PANEL_LIGHTER = "#3A3A3A"
COLOR_ACCENT = "#0094FF"
COLOR_ACCENT_HOVER = "#2CA5FF"
COLOR_ACCENT_PRESSED = "#0078CC"
COLOR_SUCCESS = "#2ECC71"
COLOR_SUCCESS_HOVER = "#38D97F"
COLOR_WARNING = "#F39C12"
COLOR_ERROR = "#E74C3C"
COLOR_ERROR_HOVER = "#EF6355"
COLOR_INFO = "#3D9BE9"
COLOR_TEXT = "#F2F2F2"
COLOR_TEXT_MUTED = "#9AA0A6"
COLOR_TEXT_DISABLED = "#6E6E6E"
COLOR_BORDER = "#3A3A3A"

# Backwards-compatible aliases used by earlier code.
COLOR_CARD = COLOR_PANEL
COLOR_CARD_LIGHT = COLOR_PANEL_LIGHT

# ---------------------------------------------------------------------------
# Spacing / layout constants (shared by every page for a consistent rhythm)
# ---------------------------------------------------------------------------
SPACING_MIN = 12
SPACING_PREFERRED = 18
MARGIN_OUTER = 20
RADIUS = 9
RADIUS_SMALL = 6
CONTROL_HEIGHT = 34
BUTTON_HEIGHT = 38
PRIMARY_BUTTON_HEIGHT = 42

FONT_FAMILY = "Segoe UI"
FONT_SIZE_TITLE = 20
FONT_SIZE_SECTION = 13
FONT_SIZE_NORMAL = 10.5

STYLESHEET = f"""
* {{
    outline: none;
}}

QWidget {{
    background-color: {COLOR_BACKGROUND};
    color: {COLOR_TEXT};
    font-family: '{FONT_FAMILY}', sans-serif;
    font-size: {FONT_SIZE_NORMAL}pt;
}}

QMainWindow {{
    background-color: {COLOR_BACKGROUND};
}}

QMainWindow::separator {{
    background: {COLOR_BORDER};
    width: 1px;
    height: 1px;
}}

/* ---------------------------------------------------------------- Cards */
#Card {{
    background-color: {COLOR_PANEL};
    border-radius: {RADIUS}px;
    border: 1px solid {COLOR_BORDER};
}}

QGroupBox {{
    background-color: {COLOR_PANEL};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS}px;
    margin-top: 14px;
    padding: {SPACING_PREFERRED}px {SPACING_PREFERRED}px {SPACING_MIN}px {SPACING_PREFERRED}px;
    font-weight: 600;
    font-size: {FONT_SIZE_SECTION}pt;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    top: 2px;
    padding: 0 6px;
    color: {COLOR_TEXT};
    background-color: transparent;
}}

/* --------------------------------------------------------------- Header */
#HeaderBar {{
    background-color: {COLOR_PANEL};
    border-bottom: 1px solid {COLOR_BORDER};
}}

#HeaderTitle {{
    font-size: {FONT_SIZE_TITLE}pt;
    font-weight: 600;
    color: {COLOR_TEXT};
}}

#HeaderTitleCompact {{
    font-size: 14pt;
    font-weight: 600;
    color: {COLOR_TEXT};
}}

#HeaderSubtitle {{
    color: {COLOR_TEXT_MUTED};
    font-size: 9pt;
}}

#VDivider {{
    background-color: {COLOR_BORDER};
}}

/* --------------------------------------------------------- Status label */
#StatusConnected {{
    color: {COLOR_SUCCESS};
    font-weight: 600;
}}

#StatusDisconnected {{
    color: {COLOR_TEXT_MUTED};
    font-weight: 600;
}}

QLabel[role="section"] {{
    font-size: {FONT_SIZE_SECTION}pt;
    font-weight: 600;
    color: {COLOR_TEXT};
}}

QLabel[role="muted"] {{
    color: {COLOR_TEXT_MUTED};
    font-size: 9pt;
}}

QLabel[role="metricValue"] {{
    font-size: 13pt;
    font-weight: 600;
    color: {COLOR_TEXT};
}}

QLabel[role="metricLabel"] {{
    color: {COLOR_TEXT_MUTED};
    font-size: 9pt;
}}

/* ------------------------------------------------------------- Buttons */
QPushButton {{
    background-color: {COLOR_PANEL_LIGHT};
    color: {COLOR_TEXT};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SMALL}px;
    padding: 8px 16px;
    font-weight: 500;
    min-height: {BUTTON_HEIGHT - 16}px;
}}

QPushButton:hover {{
    border: 1px solid {COLOR_ACCENT};
    background-color: {COLOR_PANEL_LIGHTER};
}}

QPushButton:pressed {{
    background-color: {COLOR_BORDER};
}}

QPushButton:disabled {{
    color: {COLOR_TEXT_DISABLED};
    border-color: {COLOR_BORDER};
    background-color: {COLOR_PANEL};
}}

QPushButton#PrimaryButton {{
    background-color: {COLOR_ACCENT};
    color: white;
    border: none;
    font-weight: 600;
    padding: 10px 26px;
    border-radius: {RADIUS_SMALL}px;
    min-height: {PRIMARY_BUTTON_HEIGHT - 20}px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {COLOR_ACCENT_HOVER};
}}

QPushButton#PrimaryButton:pressed {{
    background-color: {COLOR_ACCENT_PRESSED};
}}

QPushButton#PrimaryButton:disabled {{
    background-color: {COLOR_BORDER};
    color: {COLOR_TEXT_DISABLED};
}}

QPushButton#SuccessButton {{
    background-color: {COLOR_SUCCESS};
    color: #0E2415;
    border: none;
    font-weight: 600;
}}

QPushButton#SuccessButton:hover {{
    background-color: {COLOR_SUCCESS_HOVER};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    border: 1px solid {COLOR_ERROR};
    color: {COLOR_ERROR};
    font-weight: 600;
}}

QPushButton#DangerButton:hover {{
    background-color: {COLOR_ERROR};
    color: white;
}}

QPushButton#DangerButton:disabled {{
    border-color: {COLOR_BORDER};
    color: {COLOR_TEXT_DISABLED};
}}

QPushButton#IconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {RADIUS_SMALL}px;
    padding: 6px 10px;
}}

QPushButton#IconButton:hover {{
    background-color: {COLOR_PANEL_LIGHTER};
    border: 1px solid {COLOR_BORDER};
}}

QPushButton#IconButton:checked {{
    background-color: {COLOR_ACCENT};
    border: 1px solid {COLOR_ACCENT};
    color: white;
}}

/* ------------------------------------------------------------- Inputs */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {COLOR_BACKGROUND};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SMALL}px;
    padding: 6px 10px;
    color: {COLOR_TEXT};
    selection-background-color: {COLOR_ACCENT};
    min-height: {CONTROL_HEIGHT - 14}px;
}}

QTextEdit, QPlainTextEdit {{
    background-color: {COLOR_BACKGROUND};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SMALL}px;
    padding: 8px;
    color: {COLOR_TEXT};
    selection-background-color: {COLOR_ACCENT};
    font-family: 'Cascadia Mono', 'Consolas', monospace;
    font-size: 9.5pt;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {COLOR_ACCENT};
}}

QLineEdit:disabled, QComboBox:disabled {{
    color: {COLOR_TEXT_DISABLED};
    background-color: {COLOR_PANEL};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox QAbstractItemView {{
    background-color: {COLOR_PANEL_LIGHT};
    border: 1px solid {COLOR_BORDER};
    selection-background-color: {COLOR_ACCENT};
    outline: none;
}}

/* --------------------------------------------------------- Checkboxes */
QCheckBox, QRadioButton {{
    spacing: 10px;
    padding: 3px 0;
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid {COLOR_BORDER};
    background-color: {COLOR_BACKGROUND};
}}

QCheckBox::indicator:hover {{
    border: 1px solid {COLOR_ACCENT};
}}

QCheckBox::indicator:checked {{
    background-color: {COLOR_ACCENT};
    border: 1px solid {COLOR_ACCENT};
}}

QCheckBox:disabled {{
    color: {COLOR_TEXT_DISABLED};
}}

QRadioButton::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 9px;
    border: 1px solid {COLOR_BORDER};
    background-color: {COLOR_BACKGROUND};
}}

QRadioButton::indicator:hover {{
    border: 1px solid {COLOR_ACCENT};
}}

QRadioButton::indicator:checked {{
    background-color: {COLOR_ACCENT};
    border: 1px solid {COLOR_ACCENT};
}}

/* ------------------------------------------------------------- Tables */
QTableWidget {{
    background-color: {COLOR_PANEL};
    alternate-background-color: {COLOR_PANEL_LIGHT};
    gridline-color: {COLOR_BORDER};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS}px;
    selection-background-color: {COLOR_ACCENT};
}}

QTableWidget::item {{
    padding: 6px 4px;
    border: none;
}}

QHeaderView::section {{
    background-color: {COLOR_PANEL_LIGHT};
    color: {COLOR_TEXT_MUTED};
    padding: 8px 6px;
    border: none;
    border-bottom: 1px solid {COLOR_BORDER};
    font-weight: 600;
    font-size: 9pt;
}}

QHeaderView::section:first {{
    border-top-left-radius: {RADIUS}px;
}}

QHeaderView::section:last {{
    border-top-right-radius: {RADIUS}px;
}}

QTableWidget::item:selected {{
    background-color: {COLOR_ACCENT};
    color: white;
}}

QTableCornerButton::section {{
    background-color: {COLOR_PANEL_LIGHT};
    border: none;
}}

/* --------------------------------------------------------- Progress bars */
QProgressBar {{
    background-color: {COLOR_BACKGROUND};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SMALL}px;
    text-align: center;
    color: {COLOR_TEXT};
    font-weight: 600;
    min-height: 22px;
}}

QProgressBar::chunk {{
    background-color: {COLOR_ACCENT};
    border-radius: 5px;
}}

QProgressBar#OverallProgress::chunk {{
    background-color: {COLOR_SUCCESS};
}}

/* ------------------------------------------------------------------ Tabs */
QTabWidget::pane {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS}px;
    top: -1px;
    background-color: transparent;
}}

QTabBar {{
    qproperty-drawBase: 0;
}}

QTabBar::tab {{
    background-color: {COLOR_PANEL};
    color: {COLOR_TEXT_MUTED};
    padding: 11px 24px;
    border-top-left-radius: {RADIUS}px;
    border-top-right-radius: {RADIUS}px;
    margin-right: 4px;
    font-weight: 600;
    font-size: 10pt;
}}

QTabBar::tab:hover {{
    color: {COLOR_TEXT};
}}

QTabBar::tab:selected {{
    background-color: {COLOR_ACCENT};
    color: white;
}}

/* -------------------------------------------------------------- Scroll */
QScrollBar:vertical {{
    background: transparent;
    width: 12px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {COLOR_BORDER};
    border-radius: 5px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{
    background: {COLOR_ACCENT};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 12px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: {COLOR_BORDER};
    border-radius: 5px;
    min-width: 24px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {COLOR_ACCENT};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QToolTip {{
    background-color: {COLOR_PANEL_LIGHT};
    color: {COLOR_TEXT};
    border: 1px solid {COLOR_ACCENT};
    padding: 6px 8px;
    border-radius: {RADIUS_SMALL}px;
}}

QSplitter::handle {{
    background-color: {COLOR_BORDER};
}}

QDialog {{
    background-color: {COLOR_BACKGROUND};
}}

/* --------------------------------------------------------------- Status bar */
QStatusBar {{
    background-color: {COLOR_PANEL};
    border-top: 1px solid {COLOR_BORDER};
    color: {COLOR_TEXT_MUTED};
    font-size: 9pt;
}}

QStatusBar::item {{
    border: none;
}}

QStatusBar QLabel {{
    color: {COLOR_TEXT_MUTED};
    padding: 2px 10px;
}}

QStatusBar QLabel[role="statusPrimary"] {{
    color: {COLOR_TEXT};
    font-weight: 600;
}}
"""


def _scale_color(hex_color: str, factor: float) -> str:
    """Lighten (factor > 1) or darken (factor < 1) a "#RRGGBB" color."""
    hex_color = hex_color.lstrip("#")
    r = max(0, min(255, int(int(hex_color[0:2], 16) * factor)))
    g = max(0, min(255, int(int(hex_color[2:4], 16) * factor)))
    b = max(0, min(255, int(int(hex_color[4:6], 16) * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


def generate_stylesheet(accent_color: str = COLOR_ACCENT, font_scale: float = 1.0) -> str:
    """Return the base stylesheet with the accent color and base font size
    swapped out, backing the Settings > Appearance accent color / font
    scaling options. With defaults, this returns exactly STYLESHEET."""
    sheet = STYLESHEET
    if accent_color and accent_color.upper() != COLOR_ACCENT.upper():
        sheet = (
            sheet.replace(COLOR_ACCENT, accent_color)
            .replace(COLOR_ACCENT_HOVER, _scale_color(accent_color, 1.15))
            .replace(COLOR_ACCENT_PRESSED, _scale_color(accent_color, 0.85))
        )
    if font_scale and abs(font_scale - 1.0) > 0.01:
        scaled_size = round(FONT_SIZE_NORMAL * font_scale, 1)
        sheet = sheet.replace(f"{FONT_SIZE_NORMAL}pt", f"{scaled_size}pt")
    return sheet
