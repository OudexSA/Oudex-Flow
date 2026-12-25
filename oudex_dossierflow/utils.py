from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from .constants import DB_FILENAME, LEGACY_DB_FILENAME, USER_GUIDES


def resource_path(relative_path: str) -> str:
    try:
        base_path = sys._MEIPASS  # type: ignore[attr-defined]
    except Exception:
        base_path = str(Path(__file__).resolve().parents[1])
    return os.path.join(base_path, relative_path)


def get_db_path() -> str:
    chosen = os.getenv("OUDEX_FLOW_DATA")   # another folder, for a demonstration
    appdata = os.getenv("APPDATA")
    if chosen:
        base_dir = Path(chosen)
    else:
        base_dir = Path(appdata) / "OudexDossierFlow" if appdata else Path.home() / ".oudex_dossierflow"
    base_dir.mkdir(parents=True, exist_ok=True)
    db_path = base_dir / DB_FILENAME
    if chosen:
        return str(db_path)
    legacy_db_path = base_dir / LEGACY_DB_FILENAME
    old_app_dir = Path(appdata) / "SuiviEquipements" if appdata else Path.home() / ".suivi_equip"
    old_db_path = old_app_dir / LEGACY_DB_FILENAME
    if not db_path.exists():
        if legacy_db_path.exists():
            legacy_db_path.replace(db_path)
        elif old_db_path.exists():
            import shutil

            shutil.copy2(old_db_path, db_path)
    return str(db_path)


def user_guide_path(language: str) -> str | None:
    """The guide in the language of the interface, else another one."""
    names = [USER_GUIDES.get(language, ""), *USER_GUIDES.values()]
    paths = (resource_path(os.path.join("docs", name)) for name in names if name)
    return next((path for path in paths if os.path.isfile(path)), None)


def natural_key(text: object) -> list[object]:
    if text is None:
        return []
    cleaned = str(text).strip().upper().replace(" ", "")
    return [int(chunk) if chunk.isdigit() else chunk for chunk in re.split(r"(\d+)", cleaned)]


def fn_sort_key(fn_text: object) -> tuple[int, list[object]]:
    text = str(fn_text).strip() if fn_text is not None else ""
    if not text:
        return (1, [])
    return (0, natural_key(text))


def normalize_container(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", "", value).upper()


def date_db_to_display(iso_date: str | None) -> str:
    if not iso_date or iso_date in {"None", ""}:
        return ""
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso_date


def date_display_to_db(display_date: str | None) -> str | None:
    if not display_date:
        return None
    try:
        return datetime.strptime(display_date, "%d/%m/%Y").strftime("%Y-%m-%d")
    except ValueError:
        return display_date


def parse_db_date(iso_date: str | None) -> QDate:
    if not iso_date:
        return QDate.currentDate()
    value = QDate.fromString(iso_date, "yyyy-MM-dd")
    return value if value.isValid() else QDate.currentDate()


def qdate_to_db(value: QDate | None) -> str | None:
    if value is None or not value.isValid():
        return None
    return value.toString("yyyy-MM-dd")


def file_timestamp(now: datetime | None = None, *, seconds: bool = False) -> str:
    value = now or datetime.now()
    return value.strftime("%Y-%m-%d_%H-%M-%S" if seconds else "%Y-%m-%d_%H-%M")


def clean_oudex_filename(kind: str, extension: str, now: datetime | None = None, project: str = "") -> str:
    clean_ext = str(extension or "").strip().lower().lstrip(".")
    if not clean_ext:
        clean_ext = "dat"
    export_date = (now or datetime.now()).strftime("%d.%m.%Y")
    normalized_kind = " ".join(str(kind or "").strip().lower().split())
    if normalized_kind == "database":
        title = "Base de données Oudex Flow"
    elif normalized_kind in {"export", "export excel", "report"}:
        title = "État équipement"
    else:
        title = str(kind or "Export Oudex Flow").strip() or "Export Oudex Flow"
    project = " ".join(re.sub(r'[<>:"/\\|?*]', " ", project).split())
    return f"{title} {project + ' ' if project else ''}{export_date}.{clean_ext}"


def make_status_icon(color: str, size: int = 16) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QIcon(pixmap)


def coalesce_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
