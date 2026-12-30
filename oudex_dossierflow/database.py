from __future__ import annotations

import os
import shutil
import sqlite3
import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .constants import ANSWER_DAYS, ANSWER_SOON, DECISIONS
from .utils import (
    coalesce_text,
    date_db_to_display,
    fn_sort_key,
    natural_key,
    normalize_container,
)


def _ascii_upper(value: str | None) -> str:
    if not value:
        return ""
    normalized = unicodedata.normalize("NFKD", str(value))
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return stripped.upper().strip()


LEGACY_STATUS_MAP = {
    "EN COURS": "in_progress",
    "IN PROGRESS": "in_progress",
    "APPROUVE (A)": "approved_a",
    "APPROUVE RESERVES (B)": "approved_b",
    "APPROUVE RESERVE (B)": "approved_b",
    "REJETE (C)": "rejected_c",
    "REJECTED (C)": "rejected_c",
}

BRIDGE_UPDATE_NOTICE_CODE = "000-MAJ-OUDEX-FLOW"
# In a query on fiches: the article was not sent again since. A rejection followed by a new submission is history.
LAST_SUBMISSION = "NOT EXISTS (SELECT 1 FROM fiches newer WHERE newer.ref_id = fiches.ref_id AND newer.id > fiches.id)"


def _unique_texts(values: list[str]) -> list[str]:
    seen: set[str] = set()
    items: list[str] = []
    for value in values:
        text = coalesce_text(value)
        if not text:
            continue
        marker = _ascii_upper(text)
        if marker in seen:
            continue
        seen.add(marker)
        items.append(text)
    return items


IMPORT_HEADER_TOKENS = {
    "CODE", "CODE ARTICLE", "CODE REF", "ARTICLE", "REF", "REFERENCE",
    "DESIGNATION", "FN", "CODE FN", "N° FN",
}


def _cell_text(value: object) -> str:
    """Text of an Excel cell; whole numbers never gain a trailing '.0'."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return coalesce_text(value)


def _days_since(iso_date: str | None, today: date) -> int | None:
    try:
        return (today - date.fromisoformat(coalesce_text(iso_date))).days
    except ValueError:
        return None


def validate_database_file(path: str | os.PathLike[str]) -> None:
    """Raise ValueError("invalid_database") unless path is a sound Oudex Flow database."""
    try:
        with open(path, "rb") as handle:
            if handle.read(16) != b"SQLite format 3\0":
                raise ValueError("invalid_database")
        with closing(sqlite3.connect(path)) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("invalid_database")
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except (OSError, sqlite3.DatabaseError) as exc:
        raise ValueError("invalid_database") from exc
    if "fiches" not in tables or not tables & {"ref", "dqe", "cri"}:
        raise ValueError("invalid_database")


@dataclass
class DashboardRow:
    item_id: int
    kind: str
    state_key: str
    values: list[str]
    ref_id: int | None = None
    fiche_id: int | None = None
    stage: int = 0
    has_order: bool = False
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class DashboardSnapshot:
    stats: dict[str, int]
    tabs: dict[str, list[DashboardRow]]


class DossierFlowRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self.connection: sqlite3.Connection | None = None
        self.cursor: sqlite3.Cursor | None = None
        self.connect()

    @property
    def conn(self) -> sqlite3.Connection:
        assert self.connection is not None
        return self.connection

    @property
    def cur(self) -> sqlite3.Cursor:
        assert self.cursor is not None
        return self.cursor

    def connect(self) -> None:
        self.connection = sqlite3.connect(self.db_path)
        self.connection.row_factory = sqlite3.Row
        self.cursor = self.connection.cursor()
        self.cur.execute("PRAGMA foreign_keys=ON;")
        self.setup_database()

    def close(self) -> None:
        if self.connection is not None:
            self.connection.commit()
            self.connection.close()
        self.connection = None
        self.cursor = None

    def reopen(self) -> None:
        self.close()
        self.connect()

    def commit(self) -> None:
        self.conn.commit()

    def table_exists(self, table_name: str) -> bool:
        self.cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        return self.cur.fetchone() is not None

    def table_columns(self, table_name: str) -> list[str]:
        self.cur.execute(f"PRAGMA table_info({table_name})")
        return [row[1] for row in self.cur.fetchall()]

    def normalize_status_code(self, value: str | None) -> str:
        if not value:
            return "in_progress"
        text = _ascii_upper(value)
        return LEGACY_STATUS_MAP.get(text, value if value in DECISIONS else "in_progress")

    def setup_database(self) -> None:
        self._migrate_legacy_schema()

        self.cur.execute(
            """
            CREATE TABLE IF NOT EXISTS ref (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_ref TEXT,
                designation TEXT,
                remarques TEXT
            )
            """
        )
        self.cur.execute(
            """
            CREATE TABLE IF NOT EXISTS fiches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fn_code TEXT,
                revision TEXT DEFAULT '01',
                ref_id INTEGER,
                designation_snap TEXT,
                date_envoi TEXT,
                ref_bordereau TEXT,
                date_retour TEXT,
                ref_bordereau_retour TEXT,
                statut TEXT,
                motif TEXT,
                date_commande TEXT,
                container_num TEXT,
                date_expedition TEXT,
                date_arrivee_port TEXT,
                date_eta TEXT,
                date_site TEXT,
                navire TEXT,
                stage INTEGER DEFAULT 1,
                FOREIGN KEY(ref_id) REFERENCES ref(id) ON DELETE CASCADE
            )
            """
        )
        self.cur.execute(
            """
            CREATE TABLE IF NOT EXISTS shipments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fiche_id INTEGER NOT NULL,
                container_num TEXT,
                navire TEXT,
                date_expedition TEXT,
                date_arrivee_port TEXT,
                date_eta TEXT,
                date_site TEXT,
                note TEXT,
                FOREIGN KEY(fiche_id) REFERENCES fiches(id) ON DELETE CASCADE
            )
            """
        )
        self.cur.execute(
            """
            CREATE TABLE IF NOT EXISTS history_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fiche_id INTEGER,
                revision TEXT,
                date_action TEXT,
                statut_old TEXT,
                motif_old TEXT,
                date_retour_old TEXT,
                FOREIGN KEY(fiche_id) REFERENCES fiches(id) ON DELETE CASCADE
            )
            """
        )
        # Choices that belong to the project, so they travel with its database.
        self.cur.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
        self._repair_legacy_fiches_unique_old_references()
        self._ensure_note_column()
        self._ensure_fiche_response_fields()
        self._ensure_fiches_resubmission_schema()
        self._repair_legacy_fiches_unique_old_references()
        self._cleanup_bridge_update_notice()
        self._ensure_fiche_uids()
        self._ensure_indexes()
        self._migrate_legacy_shipments()
        self.conn.commit()

    def _cleanup_bridge_update_notice(self) -> None:
        if not self.table_exists("ref"):
            return
        columns = self.table_columns("ref")
        code_column = "code_ref" if "code_ref" in columns else "code_dqe" if "code_dqe" in columns else ""
        if not code_column:
            return
        self.cur.execute(f"DELETE FROM ref WHERE UPPER(TRIM({code_column})) = UPPER(TRIM(?))", (BRIDGE_UPDATE_NOTICE_CODE,))

    def _migrate_legacy_schema(self) -> None:
        ref_exists = self.table_exists("ref")
        if self.table_exists("dqe") and not ref_exists:
            self.cur.execute("ALTER TABLE dqe RENAME TO ref")
            ref_exists = True
        if self.table_exists("cri") and not ref_exists:
            self.cur.execute("ALTER TABLE cri RENAME TO ref")
            ref_exists = True

        if ref_exists:
            columns = self.table_columns("ref")
            if "code_dqe" in columns and "code_ref" not in columns:
                self.cur.execute("ALTER TABLE ref RENAME COLUMN code_dqe TO code_ref")
            columns = self.table_columns("ref")
            if "code_cri" in columns and "code_ref" not in columns:
                self.cur.execute("ALTER TABLE ref RENAME COLUMN code_cri TO code_ref")

        if self.table_exists("fiches"):
            columns = self.table_columns("fiches")
            if "dqe_id" in columns and "ref_id" not in columns:
                self.cur.execute("ALTER TABLE fiches RENAME COLUMN dqe_id TO ref_id")
            columns = self.table_columns("fiches")
            if "cri_id" in columns and "ref_id" not in columns:
                self.cur.execute("ALTER TABLE fiches RENAME COLUMN cri_id TO ref_id")

    def _ensure_note_column(self) -> None:
        columns = self.table_columns("shipments")
        if "note" not in columns:
            self.cur.execute("ALTER TABLE shipments ADD COLUMN note TEXT")

    def _ensure_fiche_response_fields(self) -> None:
        columns = self.table_columns("fiches")
        if "ref_bordereau_retour" not in columns:
            self.cur.execute("ALTER TABLE fiches ADD COLUMN ref_bordereau_retour TEXT")
        if "date_levee" not in columns:   # when the reservations of an approval B were lifted
            self.cur.execute("ALTER TABLE fiches ADD COLUMN date_levee TEXT")

    def _ensure_fiche_uids(self) -> None:
        """A name for each submission that no correction changes: its documents hold to it (see attachments.py).

        Submissions from before have the same one on every computer. A new one is drawn at random: after an older
        backup is restored, an id can be given a second time. The trigger also serves older programs.
        """
        if "uid" not in self.table_columns("fiches"):
            self.cur.execute("ALTER TABLE fiches ADD COLUMN uid TEXT")
        self.cur.execute("UPDATE fiches SET uid = 'f' || id WHERE uid IS NULL")
        self.cur.execute(
            "CREATE TRIGGER IF NOT EXISTS fiches_uid AFTER INSERT ON fiches WHEN NEW.uid IS NULL"
            " BEGIN UPDATE fiches SET uid = lower(hex(randomblob(16))) WHERE id = NEW.id; END"
        )

    def answer_days(self) -> int:
        """Days without an answer before a warning; 0 means no warning."""
        row = self.cur.execute("SELECT value FROM settings WHERE name='answer_days'").fetchone()
        try:
            return max(0, int(row["value"])) if row else ANSWER_DAYS
        except (TypeError, ValueError):
            return ANSWER_DAYS

    def set_answer_days(self, days: int) -> None:
        self.cur.execute("INSERT OR REPLACE INTO settings (name, value) VALUES ('answer_days', ?)", (str(max(0, int(days))),))
        self.conn.commit()

    def _quote_ident(self, value: str) -> str:
        return '"' + str(value).replace('"', '""') + '"'

    def _table_sql(self, table_name: str) -> str:
        self.cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        row = self.cur.fetchone()
        return str(row["sql"] if row and "sql" in row.keys() else row[0] if row else "")

    def _column_info(self, table_name: str) -> list[sqlite3.Row]:
        self.cur.execute(f"PRAGMA table_info({self._quote_ident(table_name)})")
        return self.cur.fetchall()

    def _needs_fiches_fk_repair(self, table_name: str) -> bool:
        if not self.table_exists(table_name):
            return False
        if "fiches_unique_old" in self._table_sql(table_name):
            return True
        self.cur.execute(f"PRAGMA foreign_key_list({self._quote_ident(table_name)})")
        return any(str(row["table"] if "table" in row.keys() else row[2]) == "fiches_unique_old" for row in self.cur.fetchall())

    def _copy_common_columns(self, source_table: str, dest_table: str) -> None:
        source_columns = {row["name"] if "name" in row.keys() else row[1] for row in self._column_info(source_table)}
        dest_columns = {row["name"] if "name" in row.keys() else row[1] for row in self._column_info(dest_table)}
        copy_columns = [column for column in source_columns if column in dest_columns]
        if not copy_columns:
            return
        quoted_columns = ", ".join(self._quote_ident(column) for column in copy_columns)
        self.cur.execute(f"INSERT INTO {self._quote_ident(dest_table)} ({quoted_columns}) SELECT {quoted_columns} FROM {self._quote_ident(source_table)}")

    def _add_extra_columns(self, source_table: str, dest_table: str, known_columns: set[str]) -> None:
        for row in self._column_info(source_table):
            name = row["name"] if "name" in row.keys() else row[1]
            if name in known_columns or name in self.table_columns(dest_table):
                continue
            col_type = coalesce_text(row["type"] if "type" in row.keys() else row[2]) or "TEXT"
            self.cur.execute(f"ALTER TABLE {self._quote_ident(dest_table)} ADD COLUMN {self._quote_ident(name)} {col_type}")

    def _repair_legacy_fiches_unique_old_references(self) -> None:
        tables_to_repair = [
            table_name for table_name in ("shipments", "history_log")
            if self._needs_fiches_fk_repair(table_name)
        ]
        if not tables_to_repair:
            return

        self.conn.commit()
        self.cur.execute("PRAGMA foreign_keys=OFF;")
        try:
            self.cur.execute("BEGIN IMMEDIATE")
            for table_name in tables_to_repair:
                old_name = f"{table_name}_fk_old"
                self.cur.execute(f"DROP TABLE IF EXISTS {self._quote_ident(old_name)}")
                self.cur.execute(f"ALTER TABLE {self._quote_ident(table_name)} RENAME TO {self._quote_ident(old_name)}")
                if table_name == "shipments":
                    self.cur.execute(
                        """
                        CREATE TABLE shipments (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            fiche_id INTEGER NOT NULL,
                            container_num TEXT,
                            navire TEXT,
                            date_expedition TEXT,
                            date_arrivee_port TEXT,
                            date_eta TEXT,
                            date_site TEXT,
                            note TEXT,
                            FOREIGN KEY(fiche_id) REFERENCES fiches(id) ON DELETE CASCADE
                        )
                        """
                    )
                    self._add_extra_columns(
                        old_name,
                        "shipments",
                        {"id", "fiche_id", "container_num", "navire", "date_expedition", "date_arrivee_port", "date_eta", "date_site", "note"},
                    )
                elif table_name == "history_log":
                    self.cur.execute(
                        """
                        CREATE TABLE history_log (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            fiche_id INTEGER,
                            revision TEXT,
                            date_action TEXT,
                            statut_old TEXT,
                            motif_old TEXT,
                            date_retour_old TEXT,
                            FOREIGN KEY(fiche_id) REFERENCES fiches(id) ON DELETE CASCADE
                        )
                        """
                    )
                    self._add_extra_columns(
                        old_name,
                        "history_log",
                        {"id", "fiche_id", "revision", "date_action", "statut_old", "motif_old", "date_retour_old"},
                    )
                self._copy_common_columns(old_name, table_name)
                self.cur.execute(f"DROP TABLE {self._quote_ident(old_name)}")
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.cur.execute("PRAGMA foreign_keys=ON;")

    def _ensure_fiches_resubmission_schema(self) -> None:
        if not self.table_exists("fiches"):
            return
        has_unique_fn = False
        self.cur.execute("PRAGMA index_list(fiches)")
        for index_row in self.cur.fetchall():
            is_unique = bool(index_row["unique"] if "unique" in index_row.keys() else index_row[2])
            if not is_unique:
                continue
            index_name = index_row["name"] if "name" in index_row.keys() else index_row[1]
            self.cur.execute(f"PRAGMA index_info({self._quote_ident(index_name)})")
            indexed_columns = [row["name"] if "name" in row.keys() else row[2] for row in self.cur.fetchall()]
            if indexed_columns == ["fn_code"]:
                has_unique_fn = True
                break
        if not has_unique_fn:
            return

        old_columns_info = self.cur.execute("PRAGMA table_info(fiches)").fetchall()
        old_columns = [row["name"] if "name" in row.keys() else row[1] for row in old_columns_info]
        extra_columns = [
            row for row in old_columns_info
            if (row["name"] if "name" in row.keys() else row[1]) not in {
                "id",
                "fn_code",
                "revision",
                "ref_id",
                "designation_snap",
                "date_envoi",
                "ref_bordereau",
                "date_retour",
                "ref_bordereau_retour",
                "statut",
                "motif",
                "date_commande",
                "container_num",
                "date_expedition",
                "date_arrivee_port",
                "date_eta",
                "date_site",
                "navire",
                "stage",
            }
        ]

        self.conn.commit()
        self.cur.execute("PRAGMA foreign_keys=OFF;")
        self.cur.execute("PRAGMA legacy_alter_table=ON;")
        try:
            self.cur.execute("BEGIN IMMEDIATE")
            self.cur.execute("ALTER TABLE fiches RENAME TO fiches_unique_old")
            self.cur.execute(
                """
                CREATE TABLE fiches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fn_code TEXT,
                    revision TEXT DEFAULT '01',
                    ref_id INTEGER,
                    designation_snap TEXT,
                    date_envoi TEXT,
                    ref_bordereau TEXT,
                    date_retour TEXT,
                    ref_bordereau_retour TEXT,
                    statut TEXT,
                    motif TEXT,
                    date_commande TEXT,
                    container_num TEXT,
                    date_expedition TEXT,
                    date_arrivee_port TEXT,
                    date_eta TEXT,
                    date_site TEXT,
                    navire TEXT,
                    stage INTEGER DEFAULT 1,
                    FOREIGN KEY(ref_id) REFERENCES ref(id) ON DELETE CASCADE
                )
                """
            )
            for row in extra_columns:
                name = row["name"] if "name" in row.keys() else row[1]
                col_type = coalesce_text(row["type"] if "type" in row.keys() else row[2]) or "TEXT"
                self.cur.execute(f"ALTER TABLE fiches ADD COLUMN {self._quote_ident(name)} {col_type}")

            new_columns = self.table_columns("fiches")
            copy_columns = [column for column in old_columns if column in new_columns]
            quoted_columns = ", ".join(self._quote_ident(column) for column in copy_columns)
            self.cur.execute(
                f"INSERT INTO fiches ({quoted_columns}) SELECT {quoted_columns} FROM fiches_unique_old"
            )
            self.cur.execute("DROP TABLE fiches_unique_old")
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.cur.execute("PRAGMA legacy_alter_table=OFF;")
            self.cur.execute("PRAGMA foreign_keys=ON;")

    def _ensure_indexes(self) -> None:
        self.cur.execute("CREATE INDEX IF NOT EXISTS idx_ref_code_ref ON ref(code_ref)")
        self.cur.execute("CREATE INDEX IF NOT EXISTS idx_fiches_ref_id ON fiches(ref_id)")
        self.cur.execute("CREATE INDEX IF NOT EXISTS idx_fiches_stage ON fiches(stage)")
        self.cur.execute("CREATE INDEX IF NOT EXISTS idx_shipments_fiche_id ON shipments(fiche_id)")
        self.cur.execute("CREATE INDEX IF NOT EXISTS idx_shipments_container ON shipments(container_num)")

    def _migrate_legacy_shipments(self) -> None:
        if not self.table_exists("fiches") or not self.table_exists("shipments"):
            return
        self.cur.execute(
            """
            SELECT id, container_num, navire, date_expedition, date_arrivee_port, date_eta, date_site
            FROM fiches
            WHERE stage=4
            """
        )
        for row in self.cur.fetchall():
            fiche_id = row["id"]
            self.cur.execute("SELECT COUNT(*) FROM shipments WHERE fiche_id=?", (fiche_id,))
            shipment_count = self.cur.fetchone()[0]
            if shipment_count:
                continue
            values = [
                row["container_num"],
                row["navire"],
                row["date_expedition"],
                row["date_arrivee_port"],
                row["date_eta"],
                row["date_site"],
            ]
            if not any(values):
                continue
            self.cur.execute(
                """
                INSERT INTO shipments (
                    fiche_id, container_num, navire, date_expedition,
                    date_arrivee_port, date_eta, date_site
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fiche_id,
                    row["container_num"],
                    row["navire"],
                    row["date_expedition"],
                    row["date_arrivee_port"],
                    row["date_eta"],
                    row["date_site"],
                ),
            )

    def is_empty(self) -> bool:
        """No article and no sheet was ever entered."""
        return not self.conn.execute("SELECT EXISTS(SELECT 1 FROM ref) OR EXISTS(SELECT 1 FROM fiches)").fetchone()[0]

    def backup_database(self, destination: str) -> None:
        """Write a consistent copy; an existing destination is only replaced on success."""
        self.commit()
        target = Path(destination)
        if target.resolve() == Path(self.db_path).resolve():
            raise ValueError("backup_same_file")
        partial = target.with_name(target.name + ".part")
        try:
            partial.unlink(missing_ok=True)
            with closing(sqlite3.connect(partial)) as copy:
                self.conn.backup(copy)
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)

    def _overwrite_from(self, source: str | os.PathLike[str], timeout: float = 10.0) -> None:
        """Copy source into the open database, in one transaction.

        The file itself is not replaced: Windows refuses that while another
        program, or a second window of this one, has it open.
        """
        deadline = time.monotonic() + timeout

        def stop_when_late(status: int, _remaining: int, _total: int) -> None:
            # Without this, sqlite3 waits for ever for a locked database.
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() > deadline:
                raise ValueError("database_busy")

        with closing(sqlite3.connect(source)) as origin:
            origin.backup(self.conn, progress=stop_when_late)

    def restore_database(self, source: str) -> None:
        """Replace the active data, keeping the current one if anything goes wrong.

        The connection stays open all along, so a failure never leaves the program without a database.
        """
        active = Path(self.db_path)
        staged = active.with_name(active.name + ".restore")
        previous = active.with_name(active.name + ".previous")
        try:
            shutil.copyfile(source, staged)
            validate_database_file(staged)
            self.backup_database(str(previous))
            self._overwrite_from(staged)
            try:
                self.setup_database()
            except Exception:
                self.conn.rollback()
                self._overwrite_from(previous)
                raise
        finally:
            staged.unlink(missing_ok=True)
            previous.unlink(missing_ok=True)

    def reset_all_data(self) -> None:
        for table in ("history_log", "shipments", "fiches", "ref"):
            self.cur.execute(f"DELETE FROM {table}")
        self.conn.commit()

    def save_ref(self, code_ref: str, designation: str, remarks: str = "") -> int:
        code_ref = coalesce_text(code_ref)
        designation = coalesce_text(designation)
        remarks = coalesce_text(remarks)
        if not code_ref or not designation:
            raise ValueError("missing_ref_fields")
        self.cur.execute(
            "SELECT id FROM ref WHERE UPPER(TRIM(code_ref)) = UPPER(TRIM(?)) LIMIT 1",
            (code_ref,),
        )
        existing = self.cur.fetchone()
        if existing:
            raise sqlite3.IntegrityError("duplicate_ref")
        self.cur.execute(
            "INSERT INTO ref (code_ref, designation, remarques) VALUES (?, ?, ?)",
            (code_ref, designation, remarks),
        )
        self.conn.commit()
        return int(self.cur.lastrowid)

    def update_ref(self, ref_id: int, designation: str, remarks: str) -> None:
        self.cur.execute(
            "UPDATE ref SET designation=?, remarques=? WHERE id=?",
            (coalesce_text(designation), coalesce_text(remarks), ref_id),
        )
        self.conn.commit()

    def update_ref_identity(self, ref_id: int, code_ref: str, designation: str, remarks: str) -> None:
        code_ref = coalesce_text(code_ref)
        designation = coalesce_text(designation)
        remarks = coalesce_text(remarks)
        if not code_ref or not designation:
            raise ValueError("missing_ref_fields")
        self.cur.execute("SELECT code_ref FROM ref WHERE id=?", (int(ref_id),))
        current = self.cur.fetchone()
        # A code that was already there twice, such as N/A, does not prevent the correction of the rest.
        same_code = bool(current) and coalesce_text(current["code_ref"]).upper() == code_ref.upper()
        self.cur.execute(
            "SELECT id FROM ref WHERE UPPER(TRIM(code_ref)) = UPPER(TRIM(?)) AND id <> ? LIMIT 1",
            (code_ref, int(ref_id)),
        )
        if self.cur.fetchone() and not same_code:
            raise sqlite3.IntegrityError("duplicate_ref")
        self.cur.execute(
            "UPDATE ref SET code_ref=?, designation=?, remarques=? WHERE id=?",
            (code_ref, designation, remarks, int(ref_id)),
        )
        self.conn.commit()

    def fetch_available_refs(self) -> list[sqlite3.Row]:
        self.cur.execute(
            """
            SELECT id, code_ref, designation
            FROM ref
            WHERE id NOT IN (
                SELECT r2.id
                FROM ref r2
                JOIN fiches f2 ON f2.id = (
                    SELECT latest.id
                    FROM fiches latest
                    WHERE latest.ref_id = r2.id
                    ORDER BY latest.id DESC
                    LIMIT 1
                )
                WHERE IFNULL(f2.stage, 0) <> 2
            )
            """
        )
        rows = self.cur.fetchall()
        return sorted(rows, key=lambda row: natural_key(row["code_ref"]))

    def fetch_used_fn_codes(self) -> set[str]:
        self.cur.execute("SELECT fn_code FROM fiches WHERE fn_code IS NOT NULL AND TRIM(fn_code) <> ''")
        return {str(row[0]).strip() for row in self.cur.fetchall()}

    def available_fn_codes(self, upper_bound: int = 500) -> list[str]:
        used = {code.upper() for code in self.fetch_used_fn_codes()}
        generated = [f"FN{i:02d}" for i in range(0, upper_bound + 1)]
        return [code for code in generated if code not in used]

    def create_fiche(
        self,
        fn_code: str,
        ref_id: int | None,
        designation_snap: str,
        revision: str,
        date_envoi: str | None,
        ref_bordereau: str = "",
    ) -> int:
        fn_code = coalesce_text(fn_code)
        designation_snap = coalesce_text(designation_snap)
        revision = coalesce_text(revision) or "01"
        ref_bordereau = coalesce_text(ref_bordereau)
        if not fn_code or not designation_snap:
            raise ValueError("missing_fiche_fields")
        # An FN code belongs to one article; only new versions of that article may reuse it.
        self.cur.execute(
            "SELECT 1 FROM fiches WHERE UPPER(TRIM(fn_code)) = UPPER(TRIM(?)) AND ref_id IS NOT ? LIMIT 1",
            (fn_code, ref_id),
        )
        if self.cur.fetchone():
            raise sqlite3.IntegrityError("duplicate_fn")

        self.cur.execute(
            """
            INSERT INTO fiches (
                fn_code, ref_id, designation_snap, revision,
                date_envoi, ref_bordereau, statut, stage
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                fn_code,
                ref_id,
                designation_snap,
                revision,
                date_envoi,
                ref_bordereau,
                "in_progress",
            ),
        )
        self.conn.commit()
        return int(self.cur.lastrowid)

    def import_ref_excel(self, path: str) -> tuple[int, int]:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = workbook.worksheets[0]
            sheet.reset_dimensions()
            rows = []
            for raw in sheet.iter_rows(values_only=True):
                cells = [_cell_text(value) for value in raw[:3]]
                if any(cells):
                    rows.append(cells + [""] * (3 - len(cells)))
        finally:
            workbook.close()

        if rows and any(_ascii_upper(cell) in IMPORT_HEADER_TOKENS for cell in rows[0]):
            rows = rows[1:]

        try:
            result = self._import_ref_rows(rows)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return result

    def _import_ref_rows(self, rows: list[list[str]]) -> tuple[int, int]:
        new_refs = 0
        new_fiches = 0
        for code_ref, designation, fn_code in rows:
            if not code_ref or not designation:
                continue

            self.cur.execute(
                "SELECT id FROM ref WHERE UPPER(TRIM(code_ref)) = UPPER(TRIM(?)) LIMIT 1",
                (code_ref,),
            )
            ref_row = self.cur.fetchone()
            if ref_row:
                ref_id = int(ref_row["id"])
            else:
                self.cur.execute(
                    "INSERT INTO ref (code_ref, designation) VALUES (?, ?)",
                    (code_ref, designation),
                )
                ref_id = int(self.cur.lastrowid)
                new_refs += 1

            if fn_code:
                self.cur.execute("SELECT 1 FROM fiches WHERE UPPER(TRIM(fn_code)) = UPPER(TRIM(?))", (fn_code,))
                if self.cur.fetchone() is None:
                    self.cur.execute(
                        """
                        INSERT INTO fiches (
                            fn_code, ref_id, designation_snap, revision,
                            date_envoi, statut, stage
                        ) VALUES (?, ?, ?, '01', ?, ?, 1)
                        """,
                        (
                            fn_code,
                            ref_id,
                            designation,
                            datetime.now().strftime("%Y-%m-%d"),
                            "in_progress",
                        ),
                    )
                    new_fiches += 1
        return (new_refs, new_fiches)

    def get_fiche_id_for_ref(self, ref_id: int) -> int | None:
        self.cur.execute("SELECT id FROM fiches WHERE ref_id=? LIMIT 1", (ref_id,))
        row = self.cur.fetchone()
        return int(row["id"]) if row else None

    def get_fiche(self, fiche_id: int) -> sqlite3.Row | None:
        self.cur.execute("SELECT * FROM fiches WHERE id=?", (fiche_id,))
        return self.cur.fetchone()

    def get_ref(self, ref_id: int) -> sqlite3.Row | None:
        self.cur.execute("SELECT * FROM ref WHERE id=?", (ref_id,))
        return self.cur.fetchone()

    def update_fiche_identity(
        self,
        fiche_id: int,
        fn_code: str,
        designation_snap: str,
        code_ref: str | None = None,
    ) -> None:
        fn_code = coalesce_text(fn_code)
        designation_snap = coalesce_text(designation_snap)
        if not fn_code or not designation_snap:
            raise ValueError("missing_fiche_fields")
        self.cur.execute("SELECT ref_id FROM fiches WHERE id=?", (fiche_id,))
        current = self.cur.fetchone()
        current_ref_id = int(current["ref_id"]) if current and current["ref_id"] is not None else None
        if not current:
            raise ValueError("missing_fiche_fields")
        self.cur.execute(
            "SELECT id, ref_id FROM fiches WHERE UPPER(TRIM(fn_code)) = UPPER(TRIM(?)) AND id <> ?",
            (fn_code, fiche_id),
        )
        for row in self.cur.fetchall():
            other_ref_id = int(row["ref_id"]) if row["ref_id"] is not None else None
            if other_ref_id != current_ref_id:
                raise sqlite3.IntegrityError("duplicate_fn")

        normalized_code_ref = coalesce_text(code_ref) if code_ref is not None else ""
        if code_ref is not None:
            if not normalized_code_ref or current_ref_id is None:
                raise ValueError("missing_ref_fields")
            self.cur.execute(
                "SELECT id FROM ref WHERE UPPER(TRIM(code_ref)) = UPPER(TRIM(?)) AND id <> ? LIMIT 1",
                (normalized_code_ref, current_ref_id),
            )
            if self.cur.fetchone():
                raise sqlite3.IntegrityError("duplicate_ref")

        if code_ref is not None:
            self.cur.execute(
                "UPDATE ref SET code_ref=? WHERE id=?",
                (normalized_code_ref, current_ref_id),
            )
        self.cur.execute(
            "UPDATE fiches SET fn_code=?, designation_snap=? WHERE id=?",
            (fn_code, designation_snap, fiche_id),
        )
        self.conn.commit()

    def update_fiche_details(
        self,
        fiche_id: int,
        fn_code: str,
        designation_snap: str,
        code_ref: str,
        date_envoi: str | None,
        ref_bordereau: str,
        date_retour: str | None,
        ref_bordereau_retour: str,
        *,
        update_order: bool = False,
        order_date: str | None = None,
        ref_designation: str | None = None,
        remarks: str | None = None,
        revision: str | None = None,
        decision: str | None = None,
        reason: str = "",
        lifted_date: str | None = None,
    ) -> None:
        """Correct what was typed wrongly, without a line in the history. What is None stays as it is.

        With a decision, reason holds the reason of a rejection or the reservations of an approval B.
        """
        fn_code = coalesce_text(fn_code)
        designation_snap = coalesce_text(designation_snap)
        code_ref = coalesce_text(code_ref)
        ref_bordereau = coalesce_text(ref_bordereau)
        ref_bordereau_retour = coalesce_text(ref_bordereau_retour)
        self.cur.execute("SELECT * FROM fiches WHERE id=?", (int(fiche_id),))
        current = self.cur.fetchone()
        if not current or current["ref_id"] is None:
            raise ValueError("missing_fiche_fields")
        current_ref_id = int(current["ref_id"])
        # What was already empty, or there twice (the code N/A), does not prevent the correction of the rest.
        old_code = coalesce_text((self.get_ref(current_ref_id) or {"code_ref": ""})["code_ref"])
        same_code, same_fn = code_ref.upper() == old_code.upper(), fn_code.upper() == coalesce_text(current["fn_code"]).upper()
        if (not fn_code and not same_fn) or (not designation_snap and coalesce_text(current["designation_snap"])):
            raise ValueError("missing_fiche_fields")
        if not code_ref and not same_code:
            raise ValueError("missing_ref_fields")
        new_stage = int(current["stage"] or 0)
        if ref_designation is not None and not coalesce_text(ref_designation):
            raise ValueError("missing_ref_fields")

        old_revision = coalesce_text(current["revision"]) or "01"
        new_revision = coalesce_text(revision) or old_revision
        if new_revision != old_revision:
            self.cur.execute(
                "SELECT 1 FROM fiches WHERE ref_id=? AND id<>? AND TRIM(revision)=? LIMIT 1", (current_ref_id, int(fiche_id), new_revision)
            )
            if self.cur.fetchone():
                raise ValueError("revision_taken")

        old_decision = self.normalize_status_code(current["statut"])
        new_decision = decision or old_decision
        decision_changed = new_decision != old_decision
        new_reason = coalesce_text(current["motif"])
        if new_decision in {"rejected_c", "approved_b"} and decision is not None:
            new_reason = coalesce_text(reason)
        if decision_changed:
            self.cur.execute("SELECT 1 FROM fiches WHERE ref_id=? AND id>? LIMIT 1", (current_ref_id, int(fiche_id)))
            if self.cur.fetchone():
                raise ValueError("newer_submission_exists")
            approved = new_decision in {"approved_a", "approved_b"}
            if self._shipment_count(fiche_id):
                if not approved:
                    raise ValueError("fiche_has_shipments")
            else:
                new_stage = 3 if approved else 2 if new_decision == "rejected_c" else 1
            if new_decision == "rejected_c" and not new_reason:
                raise ValueError("invalid_form")
            if new_decision in {"in_progress", "approved_a"}:
                new_reason = ""
        if update_order and new_stage < 3:
            raise ValueError("invalid_order_state")

        self.cur.execute(
            "SELECT ref_id FROM fiches WHERE UPPER(TRIM(fn_code)) = UPPER(TRIM(?)) AND id <> ?",
            (fn_code, int(fiche_id)),
        )
        for row in self.cur.fetchall():
            other_ref_id = int(row["ref_id"]) if row["ref_id"] is not None else None
            if other_ref_id != current_ref_id and not same_fn:
                raise sqlite3.IntegrityError("duplicate_fn")

        self.cur.execute(
            "SELECT id FROM ref WHERE UPPER(TRIM(code_ref)) = UPPER(TRIM(?)) AND id <> ? LIMIT 1",
            (code_ref, current_ref_id),
        )
        if self.cur.fetchone() and not same_code:
            raise sqlite3.IntegrityError("duplicate_ref")

        assignments = [
            "fn_code=?",
            "designation_snap=?",
            "date_envoi=?",
            "ref_bordereau=?",
            "date_retour=?",
            "ref_bordereau_retour=?",
        ]
        values: list[object] = [
            fn_code,
            designation_snap,
            date_envoi,
            ref_bordereau,
            date_retour,
            ref_bordereau_retour,
        ]
        if revision is not None:
            assignments.append("revision=?")
            values.append(new_revision)
        if decision is not None:
            assignments += ["motif=?", "date_levee=?"]
            values += [new_reason, lifted_date if new_decision == "approved_b" else None]
        if decision_changed:
            assignments += ["statut=?", "stage=?"]
            values += [new_decision, new_stage]
        if update_order or (decision_changed and new_stage < 3):
            assignments.append("date_commande=?")
            values.append(order_date if update_order else None)
        values.append(int(fiche_id))

        try:
            self.cur.execute(
                "UPDATE ref SET code_ref=?, designation=COALESCE(?, designation), remarques=COALESCE(?, remarques) WHERE id=?",
                (
                    code_ref,
                    None if ref_designation is None else coalesce_text(ref_designation),
                    None if remarks is None else coalesce_text(remarks),
                    current_ref_id,
                ),
            )
            # The next submission keeps a copy of this one in its history: the correction goes there too.
            self.cur.execute(
                """
                UPDATE history_log
                SET revision=?, motif_old=?, date_retour_old=?,
                    date_action=CASE WHEN date_action=date_retour_old AND ? IS NOT NULL THEN ? ELSE date_action END
                WHERE fiche_id IN (SELECT id FROM fiches WHERE ref_id=? AND id>?)
                  AND revision=? AND COALESCE(motif_old, '')=? AND COALESCE(date_retour_old, '')=?
                """,
                (
                    new_revision, new_reason, date_retour, date_retour, date_retour, current_ref_id, int(fiche_id),
                    old_revision, current["motif"] or "", current["date_retour"] or "",
                ),
            )
            self.cur.execute(
                f"UPDATE fiches SET {', '.join(assignments)} WHERE id=?",
                tuple(values),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def _next_revision(self, revision: str | None) -> str:
        text = coalesce_text(revision) or "01"
        try:
            value = max(1, int(text))
        except ValueError:
            return text
        return f"{min(value + 1, 99):02d}"

    def resubmit_rejected_fiche(
        self,
        fiche_id: int,
        new_revision: str,
        date_envoi: str | None,
        ref_bordereau: str,
    ) -> int:
        self.cur.execute("SELECT * FROM fiches WHERE id=?", (fiche_id,))
        old = self.cur.fetchone()
        if not old:
            raise ValueError("missing_fiche")
        if int(old["stage"] or 0) != 2:
            raise ValueError("resubmit_only_rejected")

        ref_id = int(old["ref_id"]) if old["ref_id"] is not None else None
        if ref_id is not None:
            self.cur.execute(
                "SELECT 1 FROM fiches WHERE ref_id=? AND id>? LIMIT 1",
                (ref_id, fiche_id),
            )
            if self.cur.fetchone():
                raise ValueError("newer_submission_exists")

        revision = coalesce_text(new_revision) or self._next_revision(old["revision"])
        if revision == (coalesce_text(old["revision"]) or "01"):
            raise ValueError("revision_must_change")
        bordereau = coalesce_text(ref_bordereau)
        if not date_envoi or not bordereau:
            raise ValueError("invalid_form")

        self.cur.execute(
            """
            INSERT INTO fiches (
                fn_code, ref_id, designation_snap, revision,
                date_envoi, ref_bordereau, statut, stage
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                old["fn_code"],
                old["ref_id"],
                old["designation_snap"],
                revision,
                date_envoi,
                bordereau,
                "in_progress",
            ),
        )
        new_fiche_id = int(self.cur.lastrowid)
        self.cur.execute(
            """
            INSERT INTO history_log (
                fiche_id, revision, date_action, statut_old, motif_old, date_retour_old
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                new_fiche_id,
                coalesce_text(old["revision"]) or "01",
                old["date_retour"] or datetime.now().strftime("%Y-%m-%d"),
                self.normalize_status_code(old["statut"]),
                old["motif"],
                old["date_retour"],
            ),
        )
        self.conn.commit()
        return new_fiche_id

    def set_order_date(self, fiche_id: int, order_date: str | None) -> None:
        self.cur.execute("UPDATE fiches SET date_commande=?, stage=3 WHERE id=?", (order_date, fiche_id))
        if self._shipment_count(fiche_id):
            self._sync_fiche_delivery_state(fiche_id)
        self.conn.commit()

    def save_status_update(
        self,
        fiche_id: int,
        new_revision: str,
        decision_code: str,
        return_date: str | None,
        reason: str,
        order_date: str | None,
        mark_not_yet: bool,
        response_bordereau: str = "",
        lifted_date: str | None = None,
    ) -> None:
        """For an approval B, reason holds the reservations and lifted_date the day they were lifted."""
        self.cur.execute(
            "SELECT revision, statut, motif, date_retour FROM fiches WHERE id=?",
            (fiche_id,),
        )
        old = self.cur.fetchone()
        if not old:
            raise ValueError("missing_fiche")

        has_shipments = self._shipment_count(fiche_id) > 0
        if has_shipments and decision_code not in {"approved_a", "approved_b"}:
            raise ValueError("fiche_has_shipments")

        old_revision = coalesce_text(old["revision"]) or "01"
        if new_revision != old_revision:
            self.cur.execute(
                """
                INSERT INTO history_log (
                    fiche_id, revision, date_action, statut_old, motif_old, date_retour_old
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    fiche_id,
                    old_revision,
                    datetime.now().strftime("%Y-%m-%d"),
                    self.normalize_status_code(old["statut"]),
                    old["motif"],
                    old["date_retour"],
                ),
            )

        final_stage = 1
        final_reason = ""
        final_return_date = None
        final_order_date = None
        final_response_bordereau = ""

        if decision_code == "rejected_c":
            final_stage = 2
            final_reason = coalesce_text(reason)
            final_return_date = return_date
            final_response_bordereau = coalesce_text(response_bordereau)
        elif decision_code in {"approved_a", "approved_b"}:
            final_stage = 3
            final_reason = coalesce_text(reason) if decision_code == "approved_b" else ""
            final_return_date = return_date
            final_order_date = None if mark_not_yet else order_date
            final_response_bordereau = coalesce_text(response_bordereau)
        else:
            decision_code = "in_progress"

        self.cur.execute(
            """
            UPDATE fiches
            SET revision=?, stage=?, statut=?, motif=?, date_retour=?, ref_bordereau_retour=?, date_commande=?, date_levee=?
            WHERE id=?
            """,
            (
                new_revision,
                final_stage,
                decision_code,
                final_reason,
                final_return_date,
                final_response_bordereau,
                final_order_date,
                lifted_date if decision_code == "approved_b" else None,
                fiche_id,
            ),
        )
        if has_shipments:
            # Correcting an approval must not pull a shipped fiche back to the order stage.
            self._sync_fiche_delivery_state(fiche_id)
        self.conn.commit()

    def fetch_history(self, fiche_id: int) -> list[sqlite3.Row]:
        self.cur.execute(
            """
            SELECT id, revision, statut_old, date_action, motif_old
            FROM history_log
            WHERE fiche_id=?
            ORDER BY id DESC
            """,
            (fiche_id,),
        )
        return self.cur.fetchall()

    def update_history_entry(self, history_id: int, revision: str, decision: str, date_action: str | None, reason: str) -> None:
        self.cur.execute(
            """
            UPDATE history_log
            SET revision=?, statut_old=?, motif_old=?, date_action=?,
                date_retour_old=CASE WHEN date_retour_old=date_action THEN ? ELSE date_retour_old END
            WHERE id=?
            """,
            (coalesce_text(revision) or "01", decision, coalesce_text(reason), date_action, date_action, int(history_id)),
        )
        self.conn.commit()

    def shipment_notes(self, fiche_id: int) -> str:
        """Every remark of the containers, whole, each after its container."""
        rows = [row for row in self.fetch_shipments(fiche_id) if coalesce_text(row["note"])]
        return "\n\n".join(f"{coalesce_text(row['container_num']) or '-'}\n{coalesce_text(row['note'])}" for row in reversed(rows))

    def delete_history_entry(self, history_id: int) -> None:
        self.cur.execute("DELETE FROM history_log WHERE id=?", (history_id,))
        self.conn.commit()

    def fetch_shipments(self, fiche_id: int) -> list[sqlite3.Row]:
        self.cur.execute(
            """
            SELECT id, fiche_id, container_num, navire, date_expedition,
                   date_arrivee_port, date_eta, date_site, note
            FROM shipments
            WHERE fiche_id=?
            ORDER BY id ASC
            """,
            (fiche_id,),
        )
        return self.cur.fetchall()

    def _shipment_count(self, fiche_id: int) -> int:
        self.cur.execute("SELECT COUNT(*) FROM shipments WHERE fiche_id=?", (fiche_id,))
        return int(self.cur.fetchone()[0])

    def get_shipment(self, shipment_id: int) -> sqlite3.Row | None:
        self.cur.execute("SELECT * FROM shipments WHERE id=?", (shipment_id,))
        return self.cur.fetchone()

    def save_shipment(
        self,
        fiche_id: int,
        shipment_id: int | None,
        container_num: str,
        carrier: str,
        departure_date: str | None,
        eta_date: str | None,
        port_date: str | None,
        site_date: str | None,
        note: str,
    ) -> int:
        payload = (
            normalize_container(container_num),
            coalesce_text(carrier),
            departure_date,
            port_date,
            eta_date,
            site_date,
            coalesce_text(note),
        )
        container = payload[0]
        others = [row for row in self.fetch_shipments(fiche_id) if row["id"] != shipment_id]
        before = next((normalize_container(row["container_num"]) for row in self.fetch_shipments(fiche_id) if row["id"] == shipment_id), None)
        # A number that was already there twice does not prevent the correction of the other fields.
        if container != before and any(ch.isalnum() for ch in container) and any(normalize_container(row["container_num"]) == container for row in others):
            raise ValueError("duplicate_container")
        if shipment_id:
            self.cur.execute(
                """
                UPDATE shipments
                SET container_num=?, navire=?, date_expedition=?, date_arrivee_port=?,
                    date_eta=?, date_site=?, note=?
                WHERE id=? AND fiche_id=?
                """,
                (*payload, shipment_id, fiche_id),
            )
            saved_id = shipment_id
        else:
            self.cur.execute(
                """
                INSERT INTO shipments (
                    container_num, navire, date_expedition, date_arrivee_port,
                    date_eta, date_site, note, fiche_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*payload, fiche_id),
            )
            saved_id = int(self.cur.lastrowid)
        self._sync_fiche_delivery_state(fiche_id)
        self.conn.commit()
        return saved_id

    def delete_shipment(self, fiche_id: int, shipment_id: int) -> None:
        self.cur.execute("DELETE FROM shipments WHERE id=? AND fiche_id=?", (shipment_id, fiche_id))
        self._sync_fiche_delivery_state(fiche_id)
        self.conn.commit()

    def _sync_fiche_delivery_state(self, fiche_id: int) -> None:
        if self._shipment_count(fiche_id) == 0:
            self.cur.execute(
                """
                UPDATE fiches
                SET stage=3,
                    container_num=NULL,
                    navire=NULL,
                    date_expedition=NULL,
                    date_arrivee_port=NULL,
                    date_eta=NULL,
                    date_site=NULL
                WHERE id=?
                """,
                (fiche_id,),
            )
            return

        self.cur.execute(
            "SELECT COUNT(*) FROM shipments WHERE fiche_id=? AND (date_site IS NULL OR TRIM(date_site)='')",
            (fiche_id,),
        )
        not_delivered = int(self.cur.fetchone()[0])
        if not_delivered == 0:
            self.cur.execute("SELECT MAX(date_site) FROM shipments WHERE fiche_id=?", (fiche_id,))
            last_site = self.cur.fetchone()[0]
            self.cur.execute("UPDATE fiches SET stage=4, date_site=? WHERE id=?", (last_site, fiche_id))
        else:
            self.cur.execute("UPDATE fiches SET stage=4, date_site=NULL WHERE id=?", (fiche_id,))

        self.cur.execute(
            """
            SELECT container_num, navire, date_expedition, date_arrivee_port, date_eta
            FROM shipments
            WHERE fiche_id=?
            ORDER BY id ASC
            LIMIT 1
            """,
            (fiche_id,),
        )
        first_row = self.cur.fetchone()
        if first_row:
            self.cur.execute(
                """
                UPDATE fiches
                SET container_num=?, navire=?, date_expedition=?, date_arrivee_port=?, date_eta=?
                WHERE id=?
                """,
                (
                    first_row["container_num"],
                    first_row["navire"],
                    first_row["date_expedition"],
                    first_row["date_arrivee_port"],
                    first_row["date_eta"],
                    fiche_id,
                ),
            )

    def build_container_index(self) -> dict[str, set[str]]:
        index: dict[str, set[str]] = {}

        self.cur.execute(
            """
            SELECT s.container_num, f.fn_code
            FROM shipments s
            JOIN fiches f ON f.id = s.fiche_id
            WHERE s.container_num IS NOT NULL AND TRIM(s.container_num) <> ''
            """
        )
        for row in self.cur.fetchall():
            container = normalize_container(row["container_num"])
            fn_code = coalesce_text(row["fn_code"])
            if container and fn_code:
                index.setdefault(container, set()).add(fn_code)

        self.cur.execute(
            """
            SELECT container_num, fn_code
            FROM fiches
            WHERE container_num IS NOT NULL AND TRIM(container_num) <> ''
            """
        )
        for row in self.cur.fetchall():
            container = normalize_container(row["container_num"])
            fn_code = coalesce_text(row["fn_code"])
            if container and fn_code:
                index.setdefault(container, set()).add(fn_code)

        return index

    def shared_with_for_container(self, container_num: str, current_fn: str, index: dict[str, set[str]] | None = None) -> str:
        normalized = normalize_container(container_num)
        if not normalized:
            return ""
        index = index or self.build_container_index()
        current_fn = coalesce_text(current_fn)
        others = [fn for fn in index.get(normalized, set()) if fn and fn != current_fn]
        return ", ".join(sorted(others, key=fn_sort_key))

    def shared_with_for_fiche(self, fiche_id: int, current_fn: str, index: dict[str, set[str]] | None = None) -> str:
        index = index or self.build_container_index()
        containers: set[str] = set()

        for row in self.fetch_shipments(fiche_id):
            containers.add(normalize_container(row["container_num"]))

        fiche = self.get_fiche(fiche_id)
        if fiche and fiche["container_num"]:
            containers.add(normalize_container(fiche["container_num"]))

        current_fn = coalesce_text(current_fn)
        others: set[str] = set()
        for container in containers:
            if container:
                others |= index.get(container, set())
        others.discard(current_fn)
        return ", ".join(sorted(others, key=fn_sort_key))

    def last_note_for_fiche(self, fiche_id: int) -> str:
        self.cur.execute(
            """
            SELECT note
            FROM shipments
            WHERE fiche_id=? AND note IS NOT NULL AND TRIM(note) <> ''
            ORDER BY id DESC
            """,
            (fiche_id,),
        )
        notes: list[str] = []
        seen: set[str] = set()
        for row in self.cur.fetchall():
            note = coalesce_text(row["note"])
            if note and note not in seen:
                seen.add(note)
                notes.append(note)
        if not notes:
            return ""
        compact = " | ".join(notes[:3])
        return compact + (" ..." if len(notes) > 3 else "")

    def count_fiches_for_refs(self, ref_ids: list[int]) -> int:
        marks = ",".join("?" * len(ref_ids))
        self.cur.execute(f"SELECT COUNT(*) FROM fiches WHERE ref_id IN ({marks})", tuple(ref_ids))
        return int(self.cur.fetchone()[0])

    def delete_refs(self, ref_ids: list[int]) -> None:
        for ref_id in ref_ids:
            self.cur.execute("DELETE FROM ref WHERE id=?", (ref_id,))
        self.conn.commit()

    def delete_fiches(self, fiche_ids: list[int]) -> None:
        for fiche_id in fiche_ids:
            self.cur.execute("DELETE FROM fiches WHERE id=?", (fiche_id,))
        self.conn.commit()

    def get_dashboard_snapshot(self, today: date | None = None) -> DashboardSnapshot:
        today = today or date.today()
        tabs: dict[str, list[DashboardRow]] = {
            "all_articles": [],
            "submitted": [],
            "not_submitted": [],
            "in_progress": [],
            "rejected": [],
            "reservations": [],
            "not_ordered": [],
            "ordered": [],
            "shipped": [],
            "in_transit": [],
            "delivered": [],
        }

        stats = {
            "non_soumis": 0,
            "en_cours": 0,
            "rejetes": 0,
            "non_commandes": 0,
            "en_transit": 0,
            "livre_site": 0,
            "late": 0,
            "no_answer": 0,
        }

        shipment_terms_by_fiche: dict[int, dict[str, list[str]]] = {}
        self.cur.execute(
            """
            SELECT fiche_id, container_num, navire
            FROM shipments
            ORDER BY fiche_id, id
            """
        )
        for shipment in self.cur.fetchall():
            fiche_id = int(shipment["fiche_id"])
            bucket = shipment_terms_by_fiche.setdefault(fiche_id, {"containers": [], "carriers": []})
            container = coalesce_text(shipment["container_num"])
            carrier = coalesce_text(shipment["navire"])
            if container:
                bucket["containers"].append(container)
            if carrier:
                bucket["carriers"].append(carrier)

        fiche_search_contexts: dict[int, dict[str, Any]] = {}
        self.cur.execute(
            """
            SELECT
                f.id,
                f.fn_code,
                f.designation_snap,
                f.revision,
                f.ref_bordereau,
                f.ref_bordereau_retour,
                f.container_num,
                f.navire,
                r.code_ref
            FROM fiches f
            LEFT JOIN ref r ON r.id = f.ref_id
            """
        )
        for fiche_row in self.cur.fetchall():
            fiche_id = int(fiche_row["id"])
            shipment_info = shipment_terms_by_fiche.get(fiche_id, {})
            containers = list(shipment_info.get("containers", []))
            carriers = list(shipment_info.get("carriers", []))
            legacy_container = coalesce_text(fiche_row["container_num"])
            legacy_carrier = coalesce_text(fiche_row["navire"])
            if legacy_container:
                containers.append(legacy_container)
            if legacy_carrier:
                carriers.append(legacy_carrier)
            search_terms = _unique_texts(
                [
                    coalesce_text(fiche_row["code_ref"]),
                    coalesce_text(fiche_row["fn_code"]),
                    coalesce_text(fiche_row["designation_snap"]),
                    coalesce_text(fiche_row["revision"]),
                    coalesce_text(fiche_row["ref_bordereau"]),
                    coalesce_text(fiche_row["ref_bordereau_retour"]),
                    *containers,
                    *carriers,
                ]
            )
            fiche_search_contexts[fiche_id] = {
                "search_terms": search_terms,
                "suggestions": _unique_texts(
                    [
                        coalesce_text(fiche_row["code_ref"]),
                        coalesce_text(fiche_row["fn_code"]),
                        coalesce_text(fiche_row["designation_snap"]),
                        *containers,
                    ]
                ),
            }

        self.cur.execute(
            """
            SELECT COUNT(*) FROM ref
            WHERE id NOT IN (
                SELECT DISTINCT ref_id FROM fiches WHERE ref_id IS NOT NULL
            )
            """
        )
        stats["non_soumis"] = int(self.cur.fetchone()[0])

        self.cur.execute("SELECT COUNT(*) FROM fiches WHERE stage=1")
        stats["en_cours"] = int(self.cur.fetchone()[0])

        self.cur.execute(f"SELECT COUNT(*) FROM fiches WHERE stage=2 AND {LAST_SUBMISSION}")
        stats["rejetes"] = int(self.cur.fetchone()[0])

        self.cur.execute("SELECT COUNT(*) FROM fiches WHERE stage=3 AND (date_commande IS NULL OR TRIM(date_commande)='')")
        stats["non_commandes"] = int(self.cur.fetchone()[0])

        self.cur.execute("SELECT COUNT(*) FROM fiches WHERE stage=4 AND (date_site IS NULL OR TRIM(date_site)='')")
        stats["en_transit"] = int(self.cur.fetchone()[0])

        self.cur.execute("SELECT COUNT(*) FROM fiches WHERE stage=4 AND date_site IS NOT NULL AND TRIM(date_site)<>''")
        stats["livre_site"] = int(self.cur.fetchone()[0])

        self.cur.execute(
            """
            SELECT
                r.id AS ref_id,
                r.code_ref,
                r.designation,
                r.remarques,
                f.stage AS stage,
                f.date_site AS date_site,
                f.date_commande AS date_commande,
                f.id AS fiche_id
            FROM ref r
            LEFT JOIN fiches f ON f.id = (
                SELECT latest.id
                FROM fiches latest
                WHERE latest.ref_id = r.id
                ORDER BY latest.id DESC
                LIMIT 1
            )
            """
        )
        all_ref_rows = sorted(self.cur.fetchall(), key=lambda row: natural_key(row["code_ref"]))
        for row in all_ref_rows:
            status_key = "status_non_submitted"
            state_key = "non"
            stage = int(row["stage"]) if row["stage"] is not None else 0
            has_order = bool(coalesce_text(row["date_commande"]))
            has_site = bool(coalesce_text(row["date_site"]))

            if stage == 1:
                status_key = "status_in_progress"
                state_key = "encours"
            elif stage == 2:
                status_key = "status_rejected"
                state_key = "rej"
            elif stage == 3:
                status_key = "status_ordered" if has_order else "status_not_ordered"
                state_key = "cmd" if has_order else "non_cde"
            elif stage == 4:
                status_key = "status_delivered" if has_site else "status_in_transit"
                state_key = "exp" if has_site else "tra"

            fiche_id = int(row["fiche_id"]) if row["fiche_id"] else None
            context = fiche_search_contexts.get(fiche_id, {}) if fiche_id else {}
            if not context:
                context = {
                    "search_terms": _unique_texts(
                        [
                            coalesce_text(row["code_ref"]),
                            coalesce_text(row["designation"]),
                            coalesce_text(row["remarques"]),
                        ]
                    ),
                    "suggestions": _unique_texts(
                        [
                            coalesce_text(row["code_ref"]),
                            coalesce_text(row["designation"]),
                        ]
                    ),
                }

            tabs["all_articles"].append(
                DashboardRow(
                    item_id=int(row["ref_id"]),
                    kind="ref",
                    state_key=state_key,
                    values=[
                        coalesce_text(row["code_ref"]),
                        coalesce_text(row["designation"]),
                        coalesce_text(row["remarques"]),
                        status_key,
                    ],
                    ref_id=int(row["ref_id"]),
                    fiche_id=fiche_id,
                    stage=stage,
                    has_order=has_order,
                    context=context,
                )
            )

        self.cur.execute("SELECT id, code_ref, designation, remarques FROM ref")
        for row in sorted(self.cur.fetchall(), key=lambda item: natural_key(item["code_ref"])):
            self.cur.execute("SELECT 1 FROM fiches WHERE ref_id=? LIMIT 1", (row["id"],))
            if self.cur.fetchone():
                continue
            tabs["not_submitted"].append(
                DashboardRow(
                    item_id=int(row["id"]),
                    kind="ref",
                    state_key="non",
                    values=[
                        coalesce_text(row["code_ref"]),
                        coalesce_text(row["designation"]),
                        coalesce_text(row["remarques"]),
                    ],
                    ref_id=int(row["id"]),
                    context={
                        "search_terms": _unique_texts(
                            [
                                coalesce_text(row["code_ref"]),
                                coalesce_text(row["designation"]),
                                coalesce_text(row["remarques"]),
                            ]
                        ),
                        "suggestions": _unique_texts(
                            [
                                coalesce_text(row["code_ref"]),
                                coalesce_text(row["designation"]),
                            ]
                        ),
                    },
                )
            )

        self.cur.execute(
            """
            SELECT f.*, r.code_ref
            FROM fiches f
            LEFT JOIN ref r ON r.id = f.ref_id
            """
        )
        fiches = sorted(self.cur.fetchall(), key=lambda row: fn_sort_key(row["fn_code"]))
        container_index = self.build_container_index()
        answer_days = self.answer_days()
        self.cur.execute(f"SELECT id FROM fiches WHERE NOT ({LAST_SUBMISSION})")
        sent_again = {int(row["id"]) for row in self.cur.fetchall()}

        for fiche in fiches:
            fiche_id = int(fiche["id"])
            fn_code = coalesce_text(fiche["fn_code"])
            stage = int(fiche["stage"] or 0)
            has_order = bool(coalesce_text(fiche["date_commande"]))
            has_site = bool(coalesce_text(fiche["date_site"]))

            state_key = "non"
            if stage == 1:
                state_key = "encours"
            elif stage == 2:
                state_key = "rej"
            elif stage == 3:
                state_key = "cmd" if has_order else "non_cde"
            elif stage == 4:
                state_key = "exp" if has_site else "tra"

            common = dict(
                item_id=fiche_id,
                kind="fiche",
                state_key=state_key,
                ref_id=int(fiche["ref_id"]) if fiche["ref_id"] else None,
                fiche_id=fiche_id,
                stage=stage,
                has_order=has_order,
                context=fiche_search_contexts.get(
                    fiche_id,
                    {
                        "search_terms": _unique_texts(
                            [
                                coalesce_text(fiche["code_ref"]),
                                fn_code,
                                coalesce_text(fiche["designation_snap"]),
                            ]
                        ),
                        "suggestions": _unique_texts(
                            [
                                coalesce_text(fiche["code_ref"]),
                                fn_code,
                                coalesce_text(fiche["designation_snap"]),
                            ]
                        ),
                    },
                ),
            )

            tabs["submitted"].append(
                DashboardRow(
                    **common,
                    values=[
                        coalesce_text(fiche["code_ref"]),
                        fn_code,
                        coalesce_text(fiche["designation_snap"]),
                        coalesce_text(fiche["revision"]),
                        date_db_to_display(fiche["date_envoi"]),
                        coalesce_text(fiche["ref_bordereau"]),
                    ],
                )
            )

            open_reservations = (
                stage >= 3 and fiche_id not in sent_again
                and self.normalize_status_code(fiche["statut"]) == "approved_b" and not coalesce_text(fiche["date_levee"])
            )
            if open_reservations:
                since = _days_since(fiche["date_retour"], today)
                tabs["reservations"].append(
                    DashboardRow(
                        **common,
                        values=[
                            coalesce_text(fiche["code_ref"]),
                            fn_code,
                            coalesce_text(fiche["designation_snap"]),
                            coalesce_text(fiche["revision"]),
                            date_db_to_display(fiche["date_retour"]),
                            coalesce_text(fiche["motif"]),
                            "" if since is None else str(max(0, since)),
                        ],
                    )
                )

            if stage == 1:
                waiting = _days_since(fiche["date_envoi"], today)
                answer = ""
                if answer_days and waiting is not None:
                    answer = "late" if waiting > answer_days else "soon" if waiting > answer_days - ANSWER_SOON else ""
                stats["no_answer"] += int(answer == "late")
                tabs["in_progress"].append(
                    DashboardRow(
                        **{**common, "context": {**common["context"], "answer": answer}},
                        values=[
                            coalesce_text(fiche["code_ref"]),
                            fn_code,
                            coalesce_text(fiche["designation_snap"]),
                            coalesce_text(fiche["revision"]),
                            date_db_to_display(fiche["date_envoi"]),
                            coalesce_text(fiche["ref_bordereau"]),
                            "" if waiting is None else str(max(0, waiting)),
                        ],
                    )
                )
            elif stage == 2 and fiche_id not in sent_again:
                tabs["rejected"].append(
                    DashboardRow(
                        **common,
                        values=[
                            coalesce_text(fiche["code_ref"]),
                            fn_code,
                            coalesce_text(fiche["designation_snap"]),
                            coalesce_text(fiche["revision"]),
                            date_db_to_display(fiche["date_retour"]),
                            coalesce_text(fiche["motif"]),
                        ],
                    )
                )
            elif stage == 3:
                if has_order:
                    tabs["ordered"].append(
                        DashboardRow(
                            **common,
                            values=[
                                coalesce_text(fiche["code_ref"]),
                                fn_code,
                                coalesce_text(fiche["designation_snap"]),
                                coalesce_text(fiche["revision"]),
                                date_db_to_display(fiche["date_retour"]),
                                date_db_to_display(fiche["date_commande"]),
                            ],
                        )
                    )
                else:
                    tabs["not_ordered"].append(
                        DashboardRow(
                            **common,
                            values=[
                                coalesce_text(fiche["code_ref"]),
                                fn_code,
                                coalesce_text(fiche["designation_snap"]),
                                coalesce_text(fiche["revision"]),
                                date_db_to_display(fiche["date_retour"]),
                                "purchase_waiting",
                            ],
                        )
                    )
                continue

            if stage == 4:
                self.cur.execute(
                    "SELECT COUNT(id) AS cnt, COUNT(NULLIF(TRIM(date_site), '')) AS arrived, MAX(date_expedition) AS last_exp, MAX(date_site) AS last_site FROM shipments WHERE fiche_id=?",
                    (fiche_id,),
                )
                aggregate = self.cur.fetchone()
                count = int(aggregate["cnt"] or 0)
                last_exp = aggregate["last_exp"]
                last_site = aggregate["last_site"]
                if count == 0 and (fiche["container_num"] or fiche["date_site"] or fiche["date_expedition"]):
                    count = 1
                    last_exp = fiche["date_expedition"]
                    last_site = fiche["date_site"]

                self.cur.execute(
                    """
                    SELECT MIN(date_eta) AS next_eta,
                           MIN(CASE WHEN IFNULL(TRIM(date_arrivee_port), '')='' THEN date_eta END) AS sea_eta
                    FROM shipments
                    WHERE fiche_id=? AND IFNULL(TRIM(date_site), '')='' AND IFNULL(TRIM(date_eta), '')<>''
                    """,
                    (fiche_id,),
                )
                pending = self.cur.fetchone()
                # Late means the ETA has passed and the container has not even reached the port.
                days_late = max(0, _days_since(pending["sea_eta"], today) or 0)

                shipment_row = DashboardRow(
                    **common,
                    values=[
                        coalesce_text(fiche["code_ref"]),
                        fn_code,
                        coalesce_text(fiche["designation_snap"]),
                        str(count),
                        date_db_to_display(last_exp),
                        date_db_to_display(last_site),
                        self.last_note_for_fiche(fiche_id),
                        self.shared_with_for_fiche(fiche_id, fn_code, container_index),
                    ],
                )
                tabs["shipped"].append(shipment_row)
                if has_site:
                    tabs["delivered"].append(shipment_row)
                    continue
                transit_row = DashboardRow(
                    **{**common, "context": {**common["context"], "late": days_late > 0}},
                    values=[
                        *shipment_row.values[:4],
                        f"{int(aggregate['arrived'] or 0)}/{count}",
                        shipment_row.values[4],
                        date_db_to_display(pending["next_eta"]),
                        str(days_late) if days_late else "",
                        *shipment_row.values[6:],
                    ],
                )
                tabs["in_transit"].append(transit_row)
                stats["late"] += int(days_late > 0)

        return DashboardSnapshot(stats=stats, tabs=tabs)
