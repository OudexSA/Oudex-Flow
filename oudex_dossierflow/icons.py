"""Interface icons, drawn from the symbol font that Windows ships (nothing to install or to license)."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap

from .palettes import current

FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")   # Windows 11, Windows 10
GLYPHS = {
    "display": "\uE7F4",
    "palette": "\ue790",
    "save": "\ue74e",
    "excel": "\ue80a",
    "word": "\ue8a5",
    "update": "\ue895",
    "guide": "\ue82d",
    "folder": "\ue838",
    "telemetry": "\ue704",
    "language": "\ue774",
    "process": "\ue9d5",
    "order": "\ue7bf",
    "logistics": "\ue7c0",
    "attachments": "\ue723",
    "edit": "\ue70f",
    "delete": "\ue74d",
    "create": "\ue710",
    "info": "\ue946",
    "backup": "\ue896",
    "restore": "\ue777",
    "exit": "\ue7e8",
    "import": "\ue8b5",
}


def icon(name: str, color: str = "", disabled: str = "") -> QIcon:
    """In the colours of the interface, unless others are given. An empty icon where neither font exists: the button keeps its text."""
    family = next((font for font in FONTS if font in QFontDatabase.families()), None)
    color, disabled = color or current().menu, disabled or current().icon_off
    result = QIcon()
    if family is None:
        return result
    for mode, shade in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled)):
        for size in (16, 32):
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            font = QFont(family)
            font.setPixelSize(size)
            painter.setFont(font)
            painter.setPen(QColor(shade))
            painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, GLYPHS[name])
            painter.end()
            result.addPixmap(pixmap, mode)
    return result
