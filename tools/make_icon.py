"""Make the pictures of the program from assets/panda.png, its icon: a free shape, nothing behind it.

usage: python tools/make_icon.py

OudexDossierFlow.ico     Windows, every size
assets/icon.png          guides
assets/logo.png          Excel and Word files
assets/mark.png          inside the windows, with a light edge: they are dark, and so are the ears
assets/chevron.png       arrow of the lists; assets/chevron_dark.png with the light colours
assets/check_*.png        tick of the check boxes
docs/banner.svg          README; docs/social-preview.png is for the settings of the repository on GitHub
"""
from __future__ import annotations

import base64
import math
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def render(size: int) -> QImage:
    picture = QImage(str(ROOT / "assets" / "panda.png")).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    while picture.width() > 2 * size:   # in steps: each point of the result is a mean of those it covers
        half = max(size, picture.width() // 2)
        picture = picture.scaled(half, half, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return picture.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def with_edge(size: int) -> QImage:
    edge = size * 0.022
    inner = render(round(size - 2 * edge))
    shape = QImage(inner)
    painter = QPainter(shape)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(shape.rect(), QColor("#EFE4D2"))
    painter.end()
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for step in range(48):
        turn = math.tau * step / 48
        painter.drawImage(QPointF(edge * (1 + math.cos(turn)), edge * (1 + math.sin(turn))), shape)
    painter.drawImage(QPointF(edge, edge), inner)
    painter.end()
    return image


def banner(width: int, height: int) -> str:
    """The name of the program beside its icon, on the light colour of the icon."""
    side = 300
    top, left = (height - side) // 2, 80
    text, middle = left + side + 40, height // 2
    picture = base64.b64encode(png(render(2 * side))).decode()
    chips, x = [], text + 4
    for label, size, fill, ink in (
        ("Français", 118, "#1F1D1B", "#FAF5EC"), ("English", 104, "#8C6D46", "#FFFFFF"),
        ("العربية", 104, "#EBDCC3", "#1F1D1B"), ("Windows · SQLite", 214, "#FFFFFF", "#6E665C"),
    ):
        chips.append(f'<rect x="{x}" y="{middle + 96}" width="{size}" height="40" rx="20" fill="{fill}"/>'
                     f'<text x="{x + size / 2}" y="{middle + 123}" text-anchor="middle" fill="{ink}">{label}</text>')
        x += size + 14
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="{width}" height="{height}" fill="#F5EFE4"/>
  <rect width="{width}" height="6" fill="#1F1D1B"/>
  <image x="{left}" y="{top}" width="{side}" height="{side}" xlink:href="data:image/png;base64,{picture}"/>
  <g font-family="Segoe UI, Helvetica, Arial, sans-serif">
    <text x="{text}" y="{middle - 32}" font-size="92" font-weight="700" fill="#1F1D1B">Oudex Flow</text>
    <text x="{text + 4}" y="{middle + 22}" font-size="34" fill="#8C6D46">From the technical file to the site</text>
    <text x="{text + 4}" y="{middle + 68}" font-size="26" fill="#6E665C">Submittals · Decisions · Orders · Containers · Deliveries</text>
    <g font-size="22" font-weight="600">{"".join(chips)}</g>
  </g>
</svg>
'''


def draw(svg: str, width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    QSvgRenderer(QByteArray(svg.replace("Segoe UI, Helvetica, Arial, sans-serif", "Segoe UI").encode("utf-8"))).render(painter)
    painter.end()
    return image


def chevron(colour: str) -> QImage:
    """The arrow of the lists and dates."""
    image = QImage(48, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(colour), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPoint(8, 16), QPoint(24, 32), QPoint(40, 16)])
    painter.end()
    return image


def check(colour: str) -> QImage:
    """The tick of the check boxes."""
    image = QImage(48, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(colour), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPoint(10, 25), QPoint(20, 35), QPoint(38, 14)])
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
    (ROOT / "assets" / "chevron.png").write_bytes(png(chevron("#E0D6C8")))
    (ROOT / "assets" / "chevron_dark.png").write_bytes(png(chevron("#4A443D")))   # for the light colours
    (ROOT / "assets" / "check_light.png").write_bytes(png(check("#FFFFFF")))
    (ROOT / "assets" / "check_dark.png").write_bytes(png(check("#1C1A18")))
    logo = render(160)
    logo.setDotsPerMeterX(round(160 / 0.0095))   # Excel prints it at its own size: 9.5 mm
    logo.setDotsPerMeterY(round(160 / 0.0095))
    (ROOT / "assets" / "logo.png").write_bytes(png(logo))
    (ROOT / "assets" / "mark.png").write_bytes(png(with_edge(256)))
    (ROOT / "docs" / "banner.svg").write_text(banner(1280, 360), encoding="utf-8", newline="\n")
    (ROOT / "docs" / "social-preview.png").write_bytes(png(draw(banner(1280, 640), 1280, 640)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
