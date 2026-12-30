"""The documents of the files: technical sheets, dispatch notes, answers.

They are kept in a database of their own beside the one of the project, so that the project stays light to back up and
to publish. A document belongs to a file by the ``uid`` of that file, which never changes. A dispatch note often covers
several files: it is attached once, and shown with every file that has the same number.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .database import DossierFlowRepository

FILENAME = "Oudex_Flow_Attachments.db"
SHEET, SENT_NOTE, RETURN_NOTE, ANSWER, OTHER = "sheet", "sent_note", "return_note", "answer", "other"
KINDS = (SHEET, SENT_NOTE, ANSWER, RETURN_NOTE, OTHER)
NUMBER_COLUMNS = {SENT_NOTE: "ref_bordereau", RETURN_NOTE: "ref_bordereau_retour"}   # shared by the files with this number
# Documents only: a published database must not be able to bring a program to the other computers.
EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".heic",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".csv", ".txt", ".msg", ".eml", ".dwg", ".dxf", ".zip",
)
MAX_SIZE = 200 * 1024 * 1024
OPENED_FOLDER = "Oudex_Flow_Documents"


@dataclass(frozen=True)
class Attachment:
    uid: str
    fiche_uid: str
    kind: str
    number: str       # of the dispatch note, when it was attached
    filename: str
    size: int
    added_at: str
    revision: str = ""      # of the submission it is shown with
    shared: bool = False    # attached to another file with the same dispatch note


def number_key(value: object) -> str:
    """058-DT-2026 and 058/DT/2026 are the same number."""
    return "".join(char for char in str(value or "").casefold() if char.isalnum())


def safe_filename(name: str) -> str:
    """Without folders or characters that Windows refuses; the name may come from another computer."""
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", str(name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    stem, extension = os.path.splitext(name)
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", stem.split(".")[0].strip()):
        stem = f"_{stem}"
    return f"{stem[:120].strip() or 'document'}{extension}"


def is_document(filename: str) -> bool:
    return os.path.splitext(filename)[1].casefold() in EXTENSIONS


def free_path(path: Path) -> Path:
    number, candidate = 2, path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def validate(path: str | os.PathLike[str]) -> None:
    """Raise ValueError("invalid_attachments") unless path is a sound database of documents."""
    try:
        with open(path, "rb") as handle:
            sound = handle.read(16) == b"SQLite format 3\0"
        if sound:
            with closing(sqlite3.connect(path)) as conn:
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                sound = {"attachments", "contents"} <= tables and conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError:
        sound = False
    if not sound:
        raise ValueError("invalid_attachments")


class AttachmentStore:
    """Opens its file for each operation only: nothing to close, and usable from a background task."""

    def __init__(self, db_path: str | os.PathLike[str]) -> None:
        self.path = Path(db_path).with_name(FILENAME)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """One transaction. The file is only made when something is written."""
        with closing(sqlite3.connect(self.path, timeout=10)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE IF NOT EXISTS contents (sha256 TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS attachments (
                    uid TEXT PRIMARY KEY,
                    fiche_uid TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    number TEXT NOT NULL DEFAULT '',
                    filename TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    added_at TEXT NOT NULL,
                    published INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            with conn:
                yield conn

    def _all(self) -> list[Attachment]:
        if not self.path.exists():
            return []
        with self._open() as conn:
            rows = conn.execute(
                "SELECT a.*, c.size FROM attachments a JOIN contents c ON c.sha256 = a.sha256 ORDER BY a.added_at, a.filename"
            ).fetchall()
        return [
            Attachment(row["uid"], row["fiche_uid"], row["kind"] if row["kind"] in KINDS else OTHER, row["number"], row["filename"], row["size"], row["added_at"])
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Which documents a file has
    # ------------------------------------------------------------------
    @staticmethod
    def _fiches(repo: DossierFlowRepository) -> list[sqlite3.Row]:
        return repo.conn.execute("SELECT id, uid, ref_id, revision, ref_bordereau, ref_bordereau_retour FROM fiches ORDER BY id").fetchall()

    def _shown(self, repo: DossierFlowRepository) -> dict[int, list[Attachment]]:
        """The documents of each submission, by its id. The present number of a dispatch note counts, not the one of that day."""
        found: dict[int, list[Attachment]] = {}
        items = self._all()
        if not items:
            return found
        fiches = self._fiches(repo)
        owners = {row["uid"]: row for row in fiches}
        same_number: dict[tuple[str, str], list[sqlite3.Row]] = {}
        for row in fiches:
            for kind, column in NUMBER_COLUMNS.items():
                if key := number_key(row[column]):
                    same_number.setdefault((kind, key), []).append(row)
        for item in items:
            owner = owners.get(item.fiche_uid)
            places = {owner["id"]: owner} if owner else {}
            if item.kind in NUMBER_COLUMNS:
                number = owner[NUMBER_COLUMNS[item.kind]] if owner else item.number
                places.update({row["id"]: row for row in same_number.get((item.kind, number_key(number)), [])})
            for fiche_id, row in places.items():
                shown = Attachment(**{**item.__dict__, "revision": str(row["revision"] or ""), "shared": row is not owner})
                found.setdefault(fiche_id, []).append(shown)
        return found

    def for_fiche(self, repo: DossierFlowRepository, fiche_id: int) -> list[Attachment]:
        """With those of the other submissions of the same article, the last submission first."""
        fiches = {row["id"]: row for row in self._fiches(repo)}
        ref_id = fiches[fiche_id]["ref_id"]
        shown, result, seen = self._shown(repo), [], set()
        for other in sorted(fiches, key=lambda item: (item == fiche_id, item), reverse=True):
            if other != fiche_id and (ref_id is None or fiches[other]["ref_id"] != ref_id):
                continue
            for item in sorted(shown.get(other, []), key=lambda entry: KINDS.index(entry.kind)):
                if item.uid not in seen:
                    seen.add(item.uid)
                    result.append(item)
        return result

    # ------------------------------------------------------------------
    # Changes
    # ------------------------------------------------------------------
    def add(self, repo: DossierFlowRepository, fiche_id: int, kind: str, source: str | os.PathLike[str]) -> str:
        source = Path(source)
        if kind not in KINDS or not is_document(source.name):
            raise ValueError("attachment_type_refused")
        size = source.stat().st_size
        if not size:
            raise ValueError("attachment_empty")
        if size > MAX_SIZE:
            raise ValueError("attachment_too_large")
        fiche = repo.get_fiche(fiche_id)
        if fiche is None:
            raise ValueError("missing_fiche")
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        number = str(fiche[NUMBER_COLUMNS[kind]] or "") if kind in NUMBER_COLUMNS else ""
        uid = uuid.uuid4().hex
        shown = {item.uid for item in self._shown(repo).get(fiche_id, []) if item.kind == kind}
        with self._open() as conn:
            same = {row["uid"] for row in conn.execute("SELECT uid FROM attachments WHERE sha256=?", (digest,))}
            if same & shown:
                raise ValueError("attachment_exists")
            conn.execute("INSERT OR IGNORE INTO contents VALUES (?, ?, ?)", (digest, len(data), data))
            conn.execute(
                "INSERT INTO attachments (uid, fiche_uid, kind, number, filename, sha256, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (uid, fiche["uid"], kind, number, safe_filename(source.name), digest, datetime.now().strftime("%Y-%m-%d %H:%M")),
            )
        return uid

    def change_kind(self, repo: DossierFlowRepository, uid: str, kind: str) -> None:
        with self._open() as conn:
            row = conn.execute("SELECT fiche_uid FROM attachments WHERE uid=?", (uid,)).fetchone()
            owner = repo.conn.execute("SELECT * FROM fiches WHERE uid=?", (row["fiche_uid"],)).fetchone() if row else None
            number = str(owner[NUMBER_COLUMNS[kind]] or "") if owner and kind in NUMBER_COLUMNS else ""
            conn.execute("UPDATE attachments SET kind=?, number=? WHERE uid=?", (kind, number, uid))

    def delete(self, uids: Iterable[str]) -> None:
        with self._open() as conn:
            conn.executemany("DELETE FROM attachments WHERE uid=?", [(uid,) for uid in uids])
            self._drop_unused(conn)

    @staticmethod
    def _drop_unused(conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM contents WHERE sha256 NOT IN (SELECT sha256 FROM attachments)")

    # ------------------------------------------------------------------
    # Copies outside of the database
    # ------------------------------------------------------------------
    def save(self, item: Attachment, target: Path) -> Path:
        with self._open() as conn:
            row = conn.execute("SELECT c.sha256, c.data FROM attachments a JOIN contents c ON c.sha256 = a.sha256 WHERE a.uid=?", (item.uid,)).fetchone()
        if row is None:
            raise ValueError("attachment_missing")
        if hashlib.sha256(row["data"]).hexdigest() != row["sha256"]:
            raise ValueError("attachment_damaged")
        target.write_bytes(row["data"])
        return target

    def copy_to_open(self, item: Attachment) -> Path:
        """A copy for the program that shows it. Read-only: a change made in it would not come back here."""
        filename = safe_filename(item.filename)
        if not is_document(filename):
            raise ValueError("attachment_type_refused")
        folder = Path(tempfile.gettempdir()) / OPENED_FOLDER / safe_filename(item.uid)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / filename
        if target.exists():
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        try:
            self.save(item, target)
        except PermissionError:   # still open in that program
            if not target.exists():
                raise
        os.chmod(target, stat.S_IREAD)
        return target

    # ------------------------------------------------------------------
    # Exchange with the other computers
    # ------------------------------------------------------------------
    def publish(self, repo: DossierFlowRepository, destination: str | os.PathLike[str]) -> int:
        """Write a copy with the documents of the present files only, and return their number."""
        target = Path(destination)
        if target.resolve() == self.path.resolve():
            raise ValueError("backup_same_file")
        wanted = {item.uid for items in self._shown(repo).values() for item in items}
        if not wanted:
            raise ValueError("attachments_none")
        partial = target.with_name(target.name + ".part")
        partial.unlink(missing_ok=True)
        try:
            with closing(sqlite3.connect(self.path)) as origin, closing(sqlite3.connect(partial)) as copy:
                origin.backup(copy)
                with copy:
                    present = [row[0] for row in copy.execute("SELECT uid FROM attachments")]
                    copy.executemany("DELETE FROM attachments WHERE uid=?", [(uid,) for uid in present if uid not in wanted])
                    copy.execute("UPDATE attachments SET published=0")
                    self._drop_unused(copy)
                copy.execute("VACUUM")   # what was deleted must not travel
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return len(wanted)

    def merge(self, source: str | os.PathLike[str], *, published: bool) -> int:
        """Take the documents of another file and return how many are new. Those added on this computer always stay.

        ``published``: the file is the reference of the organisation, so what it no longer has goes, if it came from it.
        """
        validate(source)
        with self._open():
            pass   # the tables exist
        with closing(sqlite3.connect(self.path, timeout=10)) as conn:
            conn.execute("ATTACH DATABASE ? AS other", (str(source),))
            with conn:
                before = conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0]
                removed = 0
                if published:
                    removed = conn.execute("DELETE FROM attachments WHERE published=1 AND uid NOT IN (SELECT uid FROM other.attachments)").rowcount
                    conn.execute(
                        "UPDATE attachments SET (fiche_uid, kind, number, filename) ="
                        " (SELECT o.fiche_uid, o.kind, o.number, o.filename FROM other.attachments o WHERE o.uid = attachments.uid)"
                        " WHERE published=1"
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO contents (sha256, size, data) SELECT sha256, size, data FROM other.contents"
                    " WHERE sha256 IN (SELECT sha256 FROM other.attachments)"
                )
                conn.execute(
                    "INSERT OR IGNORE INTO attachments (uid, fiche_uid, kind, number, filename, sha256, added_at, published)"
                    " SELECT uid, fiche_uid, kind, number, filename, sha256, added_at, ? FROM other.attachments",
                    (int(published),),
                )
                self._drop_unused(conn)
                after = conn.execute("SELECT COUNT(*) FROM attachments").fetchone()[0]
        return after - before + removed


def forget_opened() -> None:
    """Remove the copies made for reading; one that is still open stays until the next time."""
    folder = Path(tempfile.gettempdir()) / OPENED_FOLDER
    if not folder.is_dir():
        return
    for path in folder.glob("*/*"):
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    shutil.rmtree(folder, ignore_errors=True)


def size_text(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"

