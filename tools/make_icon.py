"""Make the icons of the program from assets/icon.svg.

usage: python tools/make_icon.py

Writes OudexDossierFlow.ico (Windows, every size) and assets/icon.png (README, guides)
and assets/chevron.png (interface) and assets/logo.png (Excel and Word files).
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(ROOT / "assets" / "icon.svg")).render(painter)
    painter.end()
    return image


def chevron() -> QImage:
    """The arrow of the lists and dates."""
    image = QImage(48, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#c7d5ea"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPoint(8, 16), QPoint(24, 32), QPoint(40, 16)])
    painter.end()
    return image


def png(image: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data.data())


def main() -> int:
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    pictures = [png(render(size)) for size in SIZES]
    offset = 6 + 16 * len(SIZES)
    header = struct.pack("<HHH", 0, 1, len(SIZES))
    for size, data in zip(SIZES, pictures, strict=True):
        header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    (ROOT / "OudexDossierFlow.ico").write_bytes(header + b"".join(pictures))
    (ROOT / "assets" / "icon.png").write_bytes(png(render(512)))
    (ROOT / "assets" / "chevron.png").write_bytes(png(chevron()))
    logo = render(160)
    logo.setDotsPerMeterX(round(160 / 0.0095))   # Excel prints it at its own size: 9.5 mm
    logo.setDotsPerMeterY(round(160 / 0.0095))
    (ROOT / "assets" / "logo.png").write_bytes(png(logo))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
