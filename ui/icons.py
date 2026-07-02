"""
Small, dependency-free icon factory for MIKROLENS SQL BACKUP.

Rather than shipping a folder of PNG/SVG assets, every icon here is drawn
on demand with QPainter as a simple flat, monochrome glyph. This keeps the
UI visually consistent (all icons share stroke width and color rules),
keeps the portable EXE lean, and avoids maintaining a separate asset
pipeline for a small, fixed icon set.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui.theme import COLOR_TEXT, COLOR_TEXT_MUTED

_DEFAULT_SIZE = 18


def _new_painter(size: int) -> tuple[QPixmap, QPainter]:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pixmap, painter


def _pen(color: str, width: float = 1.6) -> QPen:
    pen = QPen(color)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


@lru_cache(maxsize=128)
def get_icon(name: str, color: str = COLOR_TEXT, size: int = _DEFAULT_SIZE) -> QIcon:
    """Return a cached QIcon for `name`, drawn flat in `color` at `size` px."""
    drawer = _DRAWERS.get(name)
    if drawer is None:
        return QIcon()

    pixmap, painter = _new_painter(size)
    try:
        drawer(painter, size, color)
    finally:
        painter.end()
    return QIcon(pixmap)


def _draw_connect(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    m = s * 0.22
    p.drawLine(QPointF(m, m * 0.6), QPointF(m, m * 1.6))
    p.drawLine(QPointF(s - m, m * 0.6), QPointF(s - m, m * 1.6))
    body = QRectF(m * 0.7, m * 1.4, s - m * 1.4, s * 0.32)
    p.drawRoundedRect(body, 3, 3)
    p.drawLine(QPointF(s / 2, body.bottom()), QPointF(s / 2, s - m * 0.4))


def _draw_database(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    w = s * 0.74
    x = (s - w) / 2
    top = s * 0.16
    bottom = s * 0.86
    ellipse_h = s * 0.18
    p.drawEllipse(QRectF(x, top, w, ellipse_h))
    p.drawLine(QPointF(x, top + ellipse_h / 2), QPointF(x, bottom - ellipse_h / 2))
    p.drawLine(QPointF(x + w, top + ellipse_h / 2), QPointF(x + w, bottom - ellipse_h / 2))
    path = QPainterPath()
    path.moveTo(x, bottom - ellipse_h / 2)
    path.arcTo(QRectF(x, bottom - ellipse_h, w, ellipse_h), 180, 180)
    p.drawPath(path)


def _draw_backup(p: QPainter, s: int, color: str) -> None:
    _draw_database(p, s, color)
    p.setPen(_pen(color, 2.0))
    cx = s / 2
    p.drawLine(QPointF(cx, s * 0.02), QPointF(cx, s * 0.34))
    p.drawLine(QPointF(cx - s * 0.14, s * 0.2), QPointF(cx, s * 0.36))
    p.drawLine(QPointF(cx + s * 0.14, s * 0.2), QPointF(cx, s * 0.36))


def _draw_restore(p: QPainter, s: int, color: str) -> None:
    _draw_database(p, s, color)
    p.setPen(_pen(color, 2.0))
    cx = s / 2
    p.drawLine(QPointF(cx, s * 0.02), QPointF(cx, s * 0.34))
    p.drawLine(QPointF(cx - s * 0.14, s * 0.16), QPointF(cx, s * 0.02))
    p.drawLine(QPointF(cx + s * 0.14, s * 0.16), QPointF(cx, s * 0.02))


def _draw_refresh(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 2.0))
    m = s * 0.2
    rect = QRectF(m, m, s - 2 * m, s - 2 * m)
    p.drawArc(rect, 30 * 16, 260 * 16)
    tip = QPointF(rect.right(), rect.center().y() - rect.height() * 0.1)
    p.drawLine(tip, QPointF(tip.x() - s * 0.16, tip.y() - s * 0.08))
    p.drawLine(tip, QPointF(tip.x() - s * 0.02, tip.y() + s * 0.16))


def _draw_folder(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    top = s * 0.32
    path = QPainterPath()
    path.moveTo(s * 0.12, top)
    path.lineTo(s * 0.4, top)
    path.lineTo(s * 0.48, top + s * 0.1)
    path.lineTo(s * 0.88, top + s * 0.1)
    path.lineTo(s * 0.88, s * 0.82)
    path.lineTo(s * 0.12, s * 0.82)
    path.closeSubpath()
    p.drawPath(path)


def _draw_settings(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.6))
    center = QPointF(s / 2, s / 2)
    r_outer = s * 0.34
    r_inner = s * 0.16
    p.drawEllipse(center, r_inner, r_inner)
    for i in range(8):
        angle = i * 45
        p.save()
        p.translate(center)
        p.rotate(angle)
        p.drawLine(QPointF(0, r_inner + 1), QPointF(0, r_outer))
        p.restore()


def _draw_about(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.6))
    center = QPointF(s / 2, s / 2)
    r = s * 0.38
    p.drawEllipse(center, r, r)
    p.setPen(_pen(color, 2.2))
    p.drawPoint(QPointF(s / 2, s * 0.32))
    p.drawLine(QPointF(s / 2, s * 0.46), QPointF(s / 2, s * 0.7))


def _draw_history(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.6))
    center = QPointF(s / 2, s / 2 + s * 0.04)
    r = s * 0.36
    p.drawEllipse(center, r, r)
    p.drawLine(center, QPointF(center.x(), center.y() - r * 0.6))
    p.drawLine(center, QPointF(center.x() + r * 0.45, center.y()))
    p.drawLine(QPointF(s * 0.16, s * 0.1), QPointF(s * 0.3, s * 0.22))


def _draw_select_all(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    rect = QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68)
    p.drawRoundedRect(rect, 3, 3)
    p.setPen(_pen(color, 2.2))
    p.drawLine(QPointF(rect.left() + rect.width() * 0.22, rect.center().y()),
               QPointF(rect.left() + rect.width() * 0.42, rect.bottom() - rect.height() * 0.22))
    p.drawLine(QPointF(rect.left() + rect.width() * 0.42, rect.bottom() - rect.height() * 0.22),
               QPointF(rect.right() - rect.width() * 0.18, rect.top() + rect.height() * 0.24))


def _draw_unselect_all(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    rect = QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68)
    p.drawRoundedRect(rect, 3, 3)


def _draw_cancel(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 2.2))
    m = s * 0.26
    p.drawLine(QPointF(m, m), QPointF(s - m, s - m))
    p.drawLine(QPointF(s - m, m), QPointF(m, s - m))


def _draw_delete(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    body = QRectF(s * 0.26, s * 0.34, s * 0.48, s * 0.5)
    p.drawRoundedRect(body, 2, 2)
    p.drawLine(QPointF(s * 0.16, s * 0.28), QPointF(s * 0.84, s * 0.28))
    p.drawLine(QPointF(s * 0.4, s * 0.2), QPointF(s * 0.6, s * 0.2))
    p.drawLine(QPointF(s * 0.4, s * 0.44), QPointF(s * 0.4, s * 0.72))
    p.drawLine(QPointF(s * 0.6, s * 0.44), QPointF(s * 0.6, s * 0.72))


def _draw_export(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    box = QRectF(s * 0.18, s * 0.56, s * 0.64, s * 0.28)
    p.drawRoundedRect(box, 2, 2)
    p.setPen(_pen(color, 2.0))
    p.drawLine(QPointF(s / 2, s * 0.12), QPointF(s / 2, s * 0.52))
    p.drawLine(QPointF(s * 0.32, s * 0.28), QPointF(s / 2, s * 0.1))
    p.drawLine(QPointF(s * 0.68, s * 0.28), QPointF(s / 2, s * 0.1))


def _draw_new(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 2.2))
    m = s * 0.2
    p.drawLine(QPointF(s / 2, m), QPointF(s / 2, s - m))
    p.drawLine(QPointF(m, s / 2), QPointF(s - m, s / 2))


def _draw_rename(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.8))
    path = QPainterPath()
    path.moveTo(s * 0.62, s * 0.16)
    path.lineTo(s * 0.82, s * 0.36)
    path.lineTo(s * 0.34, s * 0.84)
    path.lineTo(s * 0.16, s * 0.84)
    path.lineTo(s * 0.16, s * 0.66)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(s * 0.5, s * 0.28), QPointF(s * 0.7, s * 0.48))


def _draw_save(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    body = QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68)
    p.drawRoundedRect(body, 3, 3)
    p.drawRect(QRectF(s * 0.3, s * 0.16, s * 0.4, s * 0.22))
    p.drawRect(QRectF(s * 0.28, s * 0.5, s * 0.44, s * 0.34))


def _draw_duplicate(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    back = QRectF(s * 0.32, s * 0.16, s * 0.52, s * 0.52)
    p.drawRoundedRect(back, 3, 3)
    front = QRectF(s * 0.16, s * 0.32, s * 0.52, s * 0.52)
    p.setBrush(Qt.GlobalColor.transparent)
    p.drawRoundedRect(front, 3, 3)


def _draw_import(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    box = QRectF(s * 0.18, s * 0.56, s * 0.64, s * 0.28)
    p.drawRoundedRect(box, 2, 2)
    p.setPen(_pen(color, 2.0))
    p.drawLine(QPointF(s / 2, s * 0.1), QPointF(s / 2, s * 0.5))
    p.drawLine(QPointF(s * 0.32, s * 0.34), QPointF(s / 2, s * 0.52))
    p.drawLine(QPointF(s * 0.68, s * 0.34), QPointF(s / 2, s * 0.52))


def _draw_search(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.8))
    center = QPointF(s * 0.42, s * 0.42)
    r = s * 0.26
    p.drawEllipse(center, r, r)
    p.drawLine(QPointF(center.x() + r * 0.7, center.y() + r * 0.7), QPointF(s * 0.86, s * 0.86))


def _draw_filter(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    path = QPainterPath()
    path.moveTo(s * 0.14, s * 0.2)
    path.lineTo(s * 0.86, s * 0.2)
    path.lineTo(s * 0.58, s * 0.54)
    path.lineTo(s * 0.58, s * 0.82)
    path.lineTo(s * 0.42, s * 0.72)
    path.lineTo(s * 0.42, s * 0.54)
    path.closeSubpath()
    p.drawPath(path)


def _draw_pause(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 3.0))
    p.drawLine(QPointF(s * 0.38, s * 0.22), QPointF(s * 0.38, s * 0.78))
    p.drawLine(QPointF(s * 0.62, s * 0.22), QPointF(s * 0.62, s * 0.78))


def _draw_network(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color, 1.6))
    center = QPointF(s / 2, s * 0.82)
    for r in (s * 0.18, s * 0.32, s * 0.46):
        rect = QRectF(center.x() - r, center.y() - r, r * 2, r * 2)
        p.drawArc(rect, 35 * 16, 110 * 16)
    p.setBrush(color)
    p.drawEllipse(center, 2.2, 2.2)


def _draw_details(p: QPainter, s: int, color: str) -> None:
    p.setPen(_pen(color))
    for i, frac in enumerate((0.3, 0.5, 0.7)):
        y = s * frac
        p.drawLine(QPointF(s * 0.18, y), QPointF(s * 0.82, y))


_DRAWERS = {
    "connect": _draw_connect,
    "database": _draw_database,
    "backup": _draw_backup,
    "restore": _draw_restore,
    "refresh": _draw_refresh,
    "folder": _draw_folder,
    "settings": _draw_settings,
    "about": _draw_about,
    "history": _draw_history,
    "select_all": _draw_select_all,
    "unselect_all": _draw_unselect_all,
    "cancel": _draw_cancel,
    "delete": _draw_delete,
    "export": _draw_export,
    "new": _draw_new,
    "rename": _draw_rename,
    "save": _draw_save,
    "duplicate": _draw_duplicate,
    "import": _draw_import,
    "search": _draw_search,
    "filter": _draw_filter,
    "pause": _draw_pause,
    "network": _draw_network,
    "details": _draw_details,
}


def icon(name: str, muted: bool = False, size: int = _DEFAULT_SIZE) -> QIcon:
    """Convenience wrapper: `icon("backup")` for a normal-color icon,
    `icon("backup", muted=True)` for a dimmer, secondary-action look."""
    return get_icon(name, COLOR_TEXT_MUTED if muted else COLOR_TEXT, size)
