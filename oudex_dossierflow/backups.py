"""Automatic local backups, stored in the Backups folder beside the database."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .database import DossierFlowRepository

DAILY_PREFIX = "Oudex_Flow_Auto_"
KEEP_DAILY = 30
KEEP_SAFETY = 50


def backup_dir(db_path: str) -> Path:
    path = Path(db_path).parent / "Backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def daily_backup(repo: DossierFlowRepository, now: datetime | None = None) -> Path | None:
    """Create today's backup if missing, then drop the oldest daily ones.

    Pruning only ever touches files this module named itself.
    """
    folder = backup_dir(repo.db_path)
    target = folder / f"{DAILY_PREFIX}{now or datetime.now():%Y-%m-%d}.db"
    if target.exists():
        return None
    repo.backup_database(str(target))
    for old in sorted(folder.glob(f"{DAILY_PREFIX}????-??-??.db"))[:-KEEP_DAILY]:
        old.unlink(missing_ok=True)
    return target


def safety_backup(repo: DossierFlowRepository, reason: str) -> Path:
    """Backup taken right before a destructive action (delete, reset, restore)."""
    folder = backup_dir(repo.db_path)
    prefix = f"Oudex_Flow_Before_{reason}_"
    target = folder / f"{prefix}{datetime.now():%Y-%m-%d_%H-%M-%S}.db"
    repo.backup_database(str(target))
    for old in sorted(folder.glob(f"{prefix}*.db"))[:-KEEP_SAFETY]:
        old.unlink(missing_ok=True)
    return target
