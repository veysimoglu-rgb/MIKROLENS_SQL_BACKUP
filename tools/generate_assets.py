"""
One-off helper to generate placeholder brand assets (logo.png, icon.ico)
using PySide6's QPainter, so the app ships with real, valid image files
instead of missing/broken paths.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPixmap

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")

BACKGROUND = QColor("#1E1E1E")
ACCENT = QColor("#0094FF")
ACCENT_DARK = QColor("#0060A8")
TEXT = QColor("#F0F0F0")


def _draw_mark(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, ACCENT)
    gradient.setColorAt(1.0, ACCENT_DARK)

    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(rect, size * 0.18, size * 0.18)

    painter.setPen(TEXT)
    font = QFont("Segoe UI", int(size * 0.42), QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "M")

    painter.end()
    return pixmap


def main() -> None:
    os.makedirs(ASSETS_DIR, exist_ok=True)

    logo = _draw_mark(256)
    logo_path = os.path.join(ASSETS_DIR, "logo.png")
    logo.save(logo_path, "PNG")
    print(f"Wrote {logo_path}")

    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw_mark(size))
    icon_path = os.path.join(ASSETS_DIR, "icon.ico")
    # QIcon has no direct multi-size ICO writer; save the largest pixmap as .ico,
    # which Qt/Windows both accept as a valid single-frame icon file.
    _draw_mark(256).save(icon_path, "ICO")
    print(f"Wrote {icon_path}")


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    main()
