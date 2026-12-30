"""Regression tests for the 4.5.0 data-safety, workflow and interface changes."""
from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import unittest
import zipfile
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from docx import Document
from openpyxl import Workbook, load_workbook
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from oudex_dossierflow import attachments, backups, display, drive_update, icons, projects, ui
from oudex_dossierflow.constants import BRIDGE_VERSION, TAB_DEFINITIONS, TAB_ORDER, USER_GUIDES
from oudex_dossierflow.database import DashboardRow, DossierFlowRepository
from oudex_dossierflow.exporters import _build_sheet_specs, export_to_excel, export_to_word
from oudex_dossierflow.i18n import AR_STRINGS, EN_STRINGS, FR_STRINGS, Translator


class FakeMessageBox:
    """Stands for QMessageBox: mocks placed on the Qt class itself crash PySide."""

    StandardButton = QMessageBox.StandardButton

    def __init__(self, answer: QMessageBox.StandardButton = QMessageBox.StandardButton.Yes) -> None:
        self.answer = answer
        self.shown: list[tuple[str, str]] = []

    def _show(self, kind: str, message: str) -> None:
        self.shown.append((kind, message))

    def question(self, _parent, _title, message, *_buttons):
        self._show("question", message)
        return self.answer

    def warning(self, _parent, _title, message, *_buttons) -> None:
        self._show("warning", message)

    def information(self, _parent, _title, message, *_buttons) -> None:
        self._show("information", message)


class RepoTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db_path = str(self.folder / "test.db")
        self.repo = DossierFlowRepository(self.db_path)
        self.addCleanup(lambda: self.repo.close())
        self.translator = Translator("fr")

    def fiche(self, code: str, fn: str, stage: int = 1, sent: str | None = "2026-01-01") -> int:
        ref_id = self.repo.save_ref(code, f"Article {code}")
        fiche_id = self.repo.create_fiche(fn, ref_id, f"Article {code}", "01", sent, "B")
        if stage >= 3:
            self.repo.save_status_update(fiche_id, "01", "approved_a", "2026-01-05", "", "2026-01-06", False)
        return fiche_id

    def ship(self, fiche_id: int, container: str, eta: str | None, port: str | None = None, site: str | None = None, carrier: str = "MSC") -> int:
        return self.repo.save_shipment(fiche_id, None, container, carrier, "2026-01-10", eta, port, site, "")


class DataSafetyTests(RepoTestCase):
    def test_restoring_an_invalid_file_keeps_current_data(self) -> None:
        self.repo.save_ref("1", "Kept")
        text = self.folder / "bad.db"
        text.write_text("not a database" * 50)
        foreign = self.folder / "foreign.db"
        conn = sqlite3.connect(foreign)
        conn.execute("CREATE TABLE other (id INTEGER)")
        conn.commit()
        conn.close()
        for source in (text, foreign):
            with self.assertRaisesRegex(ValueError, "invalid_database"):
                self.repo.restore_database(str(source))
            self.assertEqual(len(self.repo.fetch_available_refs()), 1)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"test.db", "bad.db", "foreign.db"})

    def test_failed_migration_rolls_back_to_previous_database(self) -> None:
        self.repo.save_ref("1", "Kept")
        source = self.folder / "copy.db"
        self.repo.backup_database(str(source))
        self.repo.save_ref("2", "Also kept")
        with patch.object(self.repo, "setup_database", side_effect=sqlite3.OperationalError("boom")):
            with self.assertRaises(sqlite3.OperationalError):
                self.repo.restore_database(str(source))
        self.assertEqual(len(self.repo.fetch_available_refs()), 2)

    def test_restore_works_while_another_window_has_the_database_open(self) -> None:
        self.repo.save_ref("1", "First")
        source = self.folder / "copy.db"
        self.repo.backup_database(str(source))
        self.repo.save_ref("2", "Second")
        with closing(sqlite3.connect(self.db_path)) as other:
            other.execute("SELECT COUNT(*) FROM ref").fetchone()
            self.repo.restore_database(str(source))
            self.assertEqual(other.execute("SELECT COUNT(*) FROM ref").fetchone()[0], 1)
        self.assertEqual(len(self.repo.fetch_available_refs()), 1)

    def test_a_locked_database_gives_an_error_and_can_be_retried(self) -> None:
        source = self.folder / "copy.db"
        self.repo.backup_database(str(source))
        self.repo.save_ref("1", "Kept")
        overwrite = self.repo._overwrite_from
        with closing(sqlite3.connect(self.db_path, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            with patch.object(self.repo, "_overwrite_from", lambda path: overwrite(path, 0.3)):
                with self.assertRaisesRegex(ValueError, "database_busy"):
                    self.repo.restore_database(str(source))
            other.execute("ROLLBACK")
        self.assertEqual(len(self.repo.fetch_available_refs()), 1)
        self.repo.restore_database(str(source))
        self.assertEqual(len(self.repo.fetch_available_refs()), 0)

    def test_backup_and_restore_round_trip(self) -> None:
        self.repo.save_ref("1", "First")
        target = self.folder / "backup.db"
        self.repo.backup_database(str(target))
        self.repo.reset_all_data()
        self.repo.restore_database(str(target))
        self.assertEqual([row["code_ref"] for row in self.repo.fetch_available_refs()], ["1"])
        with self.assertRaisesRegex(ValueError, "backup_same_file"):
            self.repo.backup_database(self.db_path)

    def test_daily_backup_runs_once_and_prunes_only_its_own_files(self) -> None:
        folder = backups.backup_dir(self.db_path)
        manual = folder / "Oudex_Flow_Backup_Before_Update_2020-01-01_00-00-00.db"
        manual.write_bytes(b"x")
        for day in range(1, 32):
            (folder / f"Oudex_Flow_Auto_2026-01-{day:02d}.db").write_bytes(b"x")
        now = datetime(2026, 2, 1, 9)
        self.assertIsNotNone(backups.daily_backup(self.repo, now))
        self.assertIsNone(backups.daily_backup(self.repo, now))
        self.assertEqual(len(list(folder.glob("Oudex_Flow_Auto_*.db"))), backups.KEEP_DAILY)
        self.assertTrue(manual.exists())


class WorkflowTests(RepoTestCase):
    def test_reprocessing_a_shipped_fiche_keeps_it_shipped(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.ship(fiche_id, "MSCU1", "2026-02-01")
        self.repo.save_status_update(fiche_id, "01", "approved_b", "2026-01-07", "", "2026-01-08", False)
        self.assertEqual(self.repo.get_fiche(fiche_id)["stage"], 4)
        self.repo.set_order_date(fiche_id, "2026-01-09")
        self.assertEqual(self.repo.get_fiche(fiche_id)["stage"], 4)
        with self.assertRaisesRegex(ValueError, "fiche_has_shipments"):
            self.repo.save_status_update(fiche_id, "02", "rejected_c", "2026-01-07", "x", None, True)
        self.assertEqual(len(self.repo.fetch_history(fiche_id)), 0)

    def test_fn_code_belongs_to_one_article(self) -> None:
        self.fiche("1", "FN01")
        other = self.repo.save_ref("2", "Other")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "duplicate_fn"):
            self.repo.create_fiche(" fn01", other, "Other", "01", None)

    def test_same_container_cannot_be_added_twice_to_a_fiche(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.ship(fiche_id, "MSCU 1", None)
        with self.assertRaisesRegex(ValueError, "duplicate_container"):
            self.ship(fiche_id, "mscu1", None)
        self.ship(fiche_id, "-", None)
        self.ship(fiche_id, "-", None)

    def test_a_container_cannot_take_the_number_of_another_one(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.ship(fiche_id, "MSCU1", None)
        second = self.ship(fiche_id, "MSCU2", None)

        def change(number: str, note: str) -> None:
            self.repo.save_shipment(fiche_id, second, number, "MSC", None, None, None, None, note)

        with self.assertRaisesRegex(ValueError, "duplicate_container"):
            change("mscu 1", "")
        self.assertEqual(self.repo.get_shipment(second)["container_num"], "MSCU2")
        change("MSCU2", "same number")
        change("MSCU3", "free number")
        self.repo.cur.execute("UPDATE shipments SET container_num='MSCU1'")   # as an older version could leave them
        change("MSCU1", "corrected")
        self.assertEqual(self.repo.get_shipment(second)["note"], "corrected")

    def test_a_rejection_counts_until_the_article_is_sent_again(self) -> None:
        fiche_id = self.fiche("1", "FN01")
        self.repo.save_status_update(fiche_id, "01", "rejected_c", "2026-01-05", "x", None, True)
        before = self.repo.get_dashboard_snapshot()
        self.assertEqual((before.stats["rejetes"], len(before.tabs["rejected"])), (1, 1))
        newer = self.repo.resubmit_rejected_fiche(fiche_id, "02", "2026-01-10", "B2")
        for decision in ("in_progress", "approved_a"):
            self.repo.save_status_update(newer, "02", decision, "2026-01-12", "", None, True)
            after = self.repo.get_dashboard_snapshot()
            self.assertEqual((after.stats["rejetes"], len(after.tabs["rejected"])), (0, 0))
            self.assertEqual({row.fiche_id for row in after.tabs["submitted"]}, {fiche_id, newer})
        rejected = next(s for s in _build_sheet_specs(self.repo, self.translator) if s.name == self.translator.t("sheet_rejected_export"))
        self.assertEqual(rejected.rows, [])
        self.repo.save_status_update(newer, "02", "rejected_c", "2026-01-12", "y", None, True)
        self.assertEqual([row.fiche_id for row in self.repo.get_dashboard_snapshot().tabs["rejected"]], [newer])

    def test_answers_are_awaited_for_the_time_of_the_project(self) -> None:
        for number, sent in enumerate(("2026-01-01", "2026-01-02", "2026-01-08", "2026-01-09", None), 1):
            self.fiche(str(number), f"FN{number:02d}", sent=sent)

        def signs() -> list[str]:
            snapshot = self.repo.get_dashboard_snapshot(date(2026, 2, 1))
            found = [row.context["answer"] for row in snapshot.tabs["in_progress"]]
            self.assertEqual(snapshot.stats["no_answer"], found.count("late"))
            return found

        self.assertEqual(signs(), ["late", "soon", "soon", "", ""])   # 31, 30, 24 and 23 days, limit 30
        self.repo.set_answer_days(23)
        self.repo.reopen()
        self.assertEqual(signs(), ["late", "late", "late", "soon", ""])
        self.repo.set_answer_days(0)
        self.assertEqual(signs(), [""] * 5)

    def test_reservations_are_followed_until_they_are_lifted(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.assertEqual(self.repo.get_dashboard_snapshot().tabs["reservations"], [])

        def decide(code: str, lifted: str | None = None) -> list[list[str]]:
            self.repo.save_status_update(fiche_id, "01", code, "2026-01-05", "Fire test", "2026-01-06", False, "", lifted)
            return [row.values for row in self.repo.get_dashboard_snapshot(date(2026, 1, 15)).tabs["reservations"]]

        self.assertEqual(decide("approved_b"), [["1", "FN01", "Article 1", "01", "05/01/2026", "Fire test", "10"]])
        self.ship(fiche_id, "MSCU1", None, site="2026-01-14")
        self.assertEqual(len(self.repo.get_dashboard_snapshot().tabs["reservations"]), 1)   # delivered, still not lifted
        self.assertEqual(decide("approved_b", "2026-01-14"), [])
        self.assertEqual(self.repo.get_fiche(fiche_id)["motif"], "Fire test")
        self.assertEqual(decide("approved_a", "2026-01-14"), [])
        self.assertEqual((self.repo.get_fiche(fiche_id)["motif"], self.repo.get_fiche(fiche_id)["date_levee"]), ("", None))

    def test_containers_on_site_are_counted(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        for number in range(5):
            self.ship(fiche_id, f"MSCU{number}", None, site="2026-02-01" if number < 3 else None)
        row = self.repo.get_dashboard_snapshot().tabs["in_transit"][0]
        self.assertEqual(row.values[TAB_DEFINITIONS["in_transit"].index("arrived_count")], "3/5")

    def test_late_and_waiting_columns(self) -> None:
        late, at_port, on_time = (self.fiche(str(n), f"FN0{n}", 3) for n in (1, 2, 3))
        self.ship(late, "A1", "2026-02-01")
        self.ship(at_port, "B1", "2026-02-01", port="2026-02-02")
        self.ship(on_time, "C1", "2026-03-01")
        waiting = self.fiche("4", "FN04")
        snapshot = self.repo.get_dashboard_snapshot(date(2026, 2, 11))
        column = TAB_DEFINITIONS["in_transit"].index("days_late")
        self.assertEqual({r.fiche_id: r.values[column] for r in snapshot.tabs["in_transit"]}, {late: "10", at_port: "", on_time: ""})
        self.assertEqual(snapshot.stats["late"], 1)
        row = next(r for r in snapshot.tabs["in_progress"] if r.fiche_id == waiting)
        self.assertEqual(row.values[TAB_DEFINITIONS["in_progress"].index("waiting_days")], "41")
        for tab_id in TAB_ORDER:
            for item in snapshot.tabs[tab_id]:
                self.assertEqual(len(item.values), len(TAB_DEFINITIONS[tab_id]), tab_id)

    def test_excel_import_keeps_codes_and_is_all_or_nothing(self) -> None:
        path = self.folder / "in.xlsx"
        book = Workbook()
        for row in ([None], ["Code article", "Désignation", "FN"], [903, "Lavabo", "FN14"], [904.0, "Douche"], [None, "x"]):
            book.active.append(row)
        book.save(path)
        with patch.object(self.repo, "_import_ref_rows", side_effect=lambda rows: self.repo.cur.execute("INSERT INTO ref (code_ref) VALUES ('z')") and 1 / 0):
            with self.assertRaises(ZeroDivisionError):
                self.repo.import_ref_excel(str(path))
        self.assertEqual(self.repo.import_ref_excel(str(path)), (2, 1))
        self.repo.cur.execute("SELECT code_ref FROM ref ORDER BY id")
        self.assertEqual([row[0] for row in self.repo.cur.fetchall()], ["903", "904"])


class DialogTests(RepoTestCase):
    def test_editing_keeps_an_empty_sent_date_empty(self) -> None:
        fiche_id = self.fiche("1", "FN01", sent=None)
        ref_id = self.repo.get_fiche(fiche_id)["ref_id"]
        ui.EditDialog(self.repo, self.translator, DashboardRow(fiche_id, "fiche", "", [], ref_id=ref_id, fiche_id=fiche_id)).accept()
        self.assertIsNone(self.repo.get_fiche(fiche_id)["date_envoi"])

    def test_the_decision_window_keeps_and_lifts_reservations(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        dialog = ui.StatusDialog(self.repo, self.translator, fiche_id)
        self.assertTrue(dialog.reason_edit.isHidden() and dialog.lifted_date.isHidden())
        dialog.decision_combo.setCurrentIndex(dialog.decision_combo.findData("approved_b"))
        self.assertFalse(dialog.reason_edit.isHidden() or dialog.lifted_date.isHidden())
        dialog.reason_edit.setText("Fire test")
        dialog.accept()
        self.assertEqual((self.repo.get_fiche(fiche_id)["motif"], self.repo.get_fiche(fiche_id)["date_levee"]), ("Fire test", None))
        again = ui.StatusDialog(self.repo, self.translator, fiche_id)
        self.assertEqual(again.reason_edit.text(), "Fire test")
        again.lifted_date.set_db_value("2026-01-20")
        again.accept()
        self.assertEqual(self.repo.get_fiche(fiche_id)["date_levee"], "2026-01-20")
        self.assertEqual(self.repo.get_fiche(fiche_id)["date_commande"], "2026-01-06")

    def test_a_backup_comes_before_the_deletion_of_a_container(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.ship(fiche_id, "MSCU1", None)
        dialog = ui.LogisticsDialog(self.repo, self.translator, fiche_id)

        def delete() -> int:
            dialog.selected_shipment_id = self.repo.fetch_shipments(fiche_id)[0]["id"]
            dialog.delete_current_shipment()
            return len(self.repo.fetch_shipments(fiche_id))

        with patch.object(ui, "confirm", return_value=True):
            with patch.object(ui.backups, "safety_backup", side_effect=OSError("disk full")), patch.object(ui.QMessageBox, "warning"):
                self.assertEqual(delete(), 1)
            self.assertEqual(delete(), 0)
        saved = list(backups.backup_dir(self.db_path).glob("Oudex_Flow_Before_Delete_*.db"))
        self.assertEqual(len(saved), 1)
        with closing(sqlite3.connect(saved[0])) as copy:
            self.assertEqual(copy.execute("SELECT container_num FROM shipments").fetchall(), [("MSCU1",)])

    def test_updating_a_container_keeps_unlisted_carrier_and_empty_dates(self) -> None:
        fiche_id = self.fiche("1", "FN01", 3)
        self.ship(fiche_id, "A1", "2026-02-01", carrier="MSC")
        odd = self.repo.save_shipment(fiche_id, None, "A2", "Local Lines", None, None, None, None, "")
        dialog = ui.LogisticsDialog(self.repo, self.translator, fiche_id)
        dialog.refresh_shipments(odd)
        self.assertEqual(len(dialog.table.selectionModel().selectedRows()), 1)
        dialog.update_current_shipment()
        saved = self.repo.get_shipment(odd)
        self.assertEqual((saved["navire"], saved["date_expedition"], saved["date_eta"]), ("Local Lines", None, None))


class ExportTests(RepoTestCase):
    def test_exports_have_article_code_real_dates_and_no_formulas(self) -> None:
        fiche_id = self.fiche("=1+1", "FN01", 3)
        self.ship(fiche_id, "A1", "2026-02-01")
        self.ship(fiche_id, "A2", None)
        self.fiche("7", "FN02")
        for language in ("ar", "fr", "en"):
            translator = Translator(language)
            path = self.folder / f"{language}.xlsx"
            export_to_excel(self.repo, str(path), translator)
            book = load_workbook(path)
            shipped = book[translator.t("sheet_shipped_export")]
            self.assertEqual((shipped["A2"].value, shipped["A2"].data_type), ("=1+1", "s"))
            self.assertEqual(shipped["G2"].value, datetime(2026, 2, 1))
            self.assertIn("A2:A3", {str(r) for r in shipped.merged_cells.ranges})
            self.assertEqual(book[translator.t("sheet_in_progress_export")]["A2"].value, "7")
            word = self.folder / f"{language}.docx"
            export_to_word(self.repo, str(word), translator)
            cells = [cell.text for table in Document(word).tables for row in table.rows for cell in row.cells]
            self.assertIn("01/02/2026", cells)

    def test_each_row_of_the_excel_file_is_one_line(self) -> None:
        long_text = "Lot 6.1 CDQE - R+4, R+3 - " * 5
        self.repo.save_ref("6.1", "Designation\nof two lines", long_text)
        path = self.folder / "x.xlsx"
        export_to_excel(self.repo, str(path), Translator("fr"))
        for sheet in load_workbook(path):
            self.assertEqual({row.height for row in sheet.row_dimensions.values()} - {None}, set(), sheet.title)
            self.assertFalse(any(cell.alignment.wrap_text for row in sheet.iter_rows() for cell in row))
        sheet = load_workbook(path).worksheets[0]
        self.assertEqual(sheet["B2"].value, "Designation of two lines")
        self.assertGreater(sheet.column_dimensions["C"].width, 90)
        self.assertLess(sheet.column_dimensions["B"].width, 35)

    def test_a_long_text_makes_the_letters_of_its_word_table_smaller(self) -> None:
        self.repo.save_ref("1", "Short")
        sizes = []
        for code, text in (("2", "Short"), ("3", "Long designation of an article " * 4)):
            self.repo.save_ref(code, text, text)
            export_to_word(self.repo, str(self.folder / "x.docx"), Translator("fr"))
            table = Document(self.folder / "x.docx").tables[0]
            sizes.append(table.rows[1].cells[0].paragraphs[0].runs[0].font.size.pt)
        self.assertEqual(sizes[0], 9)
        self.assertTrue(6 <= sizes[1] < 9, sizes)

    def test_exports_carry_the_logo_and_the_name_of_the_project(self) -> None:
        self.fiche("7", "FN02")
        for language in ("ar", "fr"):
            excel, word = self.folder / f"{language}.xlsx", self.folder / f"{language}.docx"
            export_to_excel(self.repo, str(excel), Translator(language), "NORD & SUD")
            export_to_word(self.repo, str(word), Translator(language), "NORD & SUD")
            sheet = load_workbook(excel).worksheets[0]
            self.assertEqual(sheet["A1"].fill.fgColor.rgb, "FF1F1D1B")
            with zipfile.ZipFile(excel) as package:
                self.assertIn("NORD &amp;&amp; SUD", package.read("xl/worksheets/sheet1.xml").decode())
                self.assertTrue([name for name in package.namelist() if name.startswith("xl/media/")])
                self.assertNotRegex(package.read("xl/worksheets/sheet1.xml").decode(), r"&amp;\d{3}")   # a giant font
            titles = [item.text for item in Document(word).paragraphs if item.style.name == "Heading 1"]
            self.assertEqual((len(titles), titles[0]), (7, f"{Translator(language).t('title_ref')} (1)"))
            header = Document(word).sections[0].header
            self.assertIn("NORD & SUD", header.tables[0].rows[0].cells[1].text)
            self.assertTrue(header.part.related_parts)
            for file in (excel, word):   # given to others: nothing about the author of the program
                with zipfile.ZipFile(file) as package:
                    content = b"".join(package.read(name) for name in package.namelist() if name.endswith((".xml", ".rels"))).decode()
                self.assertNotRegex(content, "(?i)soheyb|aouadi|صهيب|عوادي|@")


class UpdaterTests(unittest.TestCase):
    def test_versions_and_manifest_filenames(self) -> None:
        self.assertFalse(drive_update.is_newer_version("4.5.0", "4.5"))
        self.assertTrue(drive_update.is_newer_version("4.5.1", "4.5.0"))
        path = Path(drive_update._download_path("..\\..\\evil.exe"))
        self.addCleanup(path.parent.rmdir)
        self.assertEqual(path.name, "evil.exe")
        self.assertTrue(path.parent.name.startswith("oudex_flow_update_"))

    def test_program_update_must_be_an_executable(self) -> None:
        def fake(_file_id, dest, **_kwargs):
            Path(dest).write_text("oops")
            return dest

        with patch.object(drive_update, "download_drive_file", fake), self.assertRaisesRegex(ValueError, "installer"):
            drive_update.download_program_update({"drive_file_id": "x", "filename": "a.exe"})


class UpdateSourceTests(unittest.TestCase):
    """The shared manifest and the GitHub releases: the newest program is offered."""

    REPOSITORY = "Someone/Oudex-Flow"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def configure(self, **values) -> None:
        (self.folder / "manifest.json").write_text(json.dumps(values), encoding="utf-8")

    def check(self, drive=None, github=None) -> dict:
        def answer(value):
            def call(*_args, **_kwargs):
                if isinstance(value, Exception):
                    raise value
                return value or {}
            return call

        with patch.object(drive_update, "fetch_json", answer(drive)), patch.object(drive_update, "github_app_info", answer(github)):
            return drive_update.check_updates(str(self.folder / "x.db"), local_app_version="4.5.0", base_dir=self.folder)

    @staticmethod
    def shared(version: str) -> dict:
        return {"app": {"version": "99", "drive_file_id": "OUDEX"}, "oudex_flow": {"app": {"version": version, "drive_file_id": "FLOW"}}}

    def test_the_newest_source_wins_and_oudex_is_ignored(self) -> None:
        self.configure(update_manifest_url="https://example.org/m.json", github_repository=self.REPOSITORY)
        release = {"version": "4.7.0", "url": "https://github.com/x", "sha256": "0" * 64}
        self.assertEqual(self.check(self.shared("4.6.0"), release)["app_info"], release)
        self.assertEqual(self.check(self.shared("4.8.0"), release)["app_info"]["drive_file_id"], "FLOW")
        self.assertEqual(self.check(self.shared("4.5.0"))["status"], "up_to_date")

    def test_one_broken_source_does_not_hide_the_other(self) -> None:
        self.configure(update_manifest_url="https://example.org/m.json", github_repository=self.REPOSITORY)
        self.assertEqual(self.check(self.shared("4.6.0"), OSError("offline"))["status"], "available")
        with self.assertRaises(OSError):
            self.check(self.shared("4.5.0"), OSError("offline"))

    def test_without_any_source_nothing_is_asked(self) -> None:
        self.configure(product="Oudex Flow")
        self.assertEqual(self.check(OSError(), OSError())["status"], "not_configured")

    def test_a_release_needs_its_installer_and_its_digest(self) -> None:
        name = "Oudex_Flow_Setup_4.6.0.exe"
        asset = {"name": name, "digest": "sha256:" + "a" * 64, "browser_download_url": f"https://github.com/{self.REPOSITORY}/releases/download/v4.6.0/{name}"}

        def info(**changes) -> dict:
            body = json.dumps([{"tag_name": "v4.6.0", "assets": [{**asset, **changes}]}]).encode()
            with patch.object(drive_update.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(body)):
                return drive_update.github_app_info(self.REPOSITORY)

        self.assertEqual((info()["version"], info()["sha256"]), ("4.6.0", "a" * 64))
        self.assertEqual(info(digest=None), {})
        self.assertEqual(info(name="other.exe"), {})
        self.assertEqual(info(browser_download_url="https://example.org/" + name), {})

    def test_the_numbers_start_again_after_4_5(self) -> None:
        newer = drive_update.is_newer_version
        order = ["", "4.4.5", "4.5.2", BRIDGE_VERSION, "1.0.0", "1.0.1", "1.1.0", "2.0.0", "4.6.0", "5.0.0"]
        for index, older in enumerate(order):
            for later in order[index + 1:]:
                self.assertTrue(newer(later, older), (later, older))
                self.assertFalse(newer(older, later), (older, later))
        self.assertTrue(newer("2027-01-01-10H00", "2026-12-24-17H45"))   # databases have dates

        def release(version: str, **values) -> dict:
            name = f"Oudex_Flow_Setup_{version}.exe"
            url = f"https://github.com/{self.REPOSITORY}/releases/download/v{version}/{name}"
            return {"tag_name": f"v{version}", "assets": [{"name": name, "digest": "sha256:" + "a" * 64, "browser_download_url": url}], **values}

        published = [release(BRIDGE_VERSION), release("1.2.0", prerelease=True), release("1.0.0"), release("1.1.0"), release("4.5.2")]
        with patch.object(drive_update.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(json.dumps(published).encode())):
            self.assertEqual(drive_update.github_app_info(self.REPOSITORY)["version"], "1.1.0")

    def test_a_github_installer_is_checked_before_use(self) -> None:
        def fake(_url, dest, **_kwargs):
            Path(dest).write_bytes(b"MZ changed")
            return dest

        with patch.object(drive_update, "download_file", fake), self.assertRaisesRegex(ValueError, "checksum"):
            drive_update.download_program_update({"url": "https://github.com/x", "filename": "a.exe", "sha256": "0" * 64})


class DisplayTests(unittest.TestCase):
    def test_automatic_size_only_makes_small_screens_smaller(self) -> None:
        for screen, expected in (((1920, 1080), 100), ((1366, 768), 100), ((1280, 720), 90), ((1093, 614), 75), ((800, 600), 70), ((0, 0), 100)):
            self.assertEqual(display.automatic_size(*screen), expected, screen)

    def test_the_chosen_size_wins_and_a_wrong_one_is_ignored(self) -> None:
        for stored, expected in (("80", 0.8), (75, 0.75), ("7", 0.9), ("x", 0.9), (100, None)):
            settings = type("Settings", (), {"value": lambda _self, _key, _default, stored=stored: stored})()
            with (
                patch.object(display, "QSettings", lambda *_names, settings=settings: settings),
                patch.object(display, "screen_size", lambda: (1280, 720)),
                patch.dict(os.environ),
            ):
                os.environ.pop(display.VARIABLE, None)
                display.prepare()
                self.assertEqual(os.environ.get(display.VARIABLE), None if expected is None else str(expected))
                display.forget()
                self.assertNotIn(display.VARIABLE, os.environ)


class ProjectTests(RepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.list = projects.ProjectList(self.db_path)

    def test_the_main_project_keeps_its_database_and_names_are_unique(self) -> None:
        self.assertEqual(self.list.path(projects.MAIN), self.db_path)
        self.assertEqual(self.list.items(), [projects.Project(projects.MAIN, "")])
        self.list.rename(projects.MAIN, " NORD ")
        for name, error in (("nord", "taken"), ("  ", "invalid"), ("x" * 41, "invalid")):
            with self.assertRaisesRegex(ValueError, error):
                self.list.create(name)
        for name in ("SUD", "CON", "a/b:c", "نواكشوط"):
            DossierFlowRepository(self.list.path(self.list.create(name))).close()
        self.assertEqual({item.name for item in self.list.items()}, {"NORD", "SUD", "CON", "a/b:c", "نواكشوط"})

    def test_projects_are_found_without_their_list(self) -> None:
        key = self.list.create("SUD")
        DossierFlowRepository(self.list.path(key)).close()
        self.list.select(key)
        self.assertEqual(self.list.current().name, "SUD")
        self.list.file.write_text("broken", encoding="utf-8")
        self.assertEqual([item.key for item in self.list.items()], [projects.MAIN, key])
        self.assertEqual(self.list.current().key, projects.MAIN)

    def test_a_project_never_receives_the_database_of_another(self) -> None:
        main, own = {"version": "1", "drive_file_id": "NORD"}, {"version": "2", "drive_file_id": "SUD"}
        manifest = {"oudex_dossierflow": {"data_db_only": main}}
        self.assertEqual(drive_update.manifest_database_info(manifest), main)
        self.assertEqual(drive_update.manifest_database_info(manifest, "SUD"), {})
        manifest["oudex_dossierflow"]["projects"] = {"Sud": {"data_db_only": own}}
        self.assertEqual(drive_update.manifest_database_info(manifest, "SUD"), own)
        self.assertEqual(drive_update.manifest_database_info(manifest), main)

    MANIFEST = {
        "oudex_flow": {
            "main_project": "NORD",
            "main_password": "wordnord",
            "data_db_only": {"version": "2026-01-01", "drive_file_id": "N" * 30},
            "projects": {"SUD": {"password": "wordsud", "data_db_only": {"version": "2026-01-02", "drive_file_id": "S" * 30}}},
        }
    }

    def offered(self, manifest: dict, **scope) -> str:
        with (
            patch.object(drive_update, "update_manifest_url", return_value="https://example.test"),
            patch.object(drive_update, "github_repository", return_value=""),
            patch.object(drive_update, "fetch_json", return_value=manifest),
        ):
            result = drive_update.check_updates(self.db_path, **scope)
        return str(result["data_info"].get("drive_file_id", ""))[:1] if result["data_update"] else ""

    def test_a_project_receives_the_database_of_its_name_once_it_is_open(self) -> None:
        both = ["nord", "sud"]
        for name, main, opened, expected in (
            ("", True, [], ""), ("", True, ["sud"], ""), ("", True, ["nord"], "N"), ("Old name", True, both, "N"),
            ("Sud", True, both, "S"), ("sud", False, ["sud"], "S"), ("SUD", False, ["nord"], ""),
            ("Nord", False, both, "N"), ("Other", False, both, ""),
        ):
            with self.subTest(name=name, main=main, opened=opened):
                self.assertEqual(self.offered(self.MANIFEST, project=name, main=main, opened=opened), expected)

    def test_a_manifest_without_words_works_as_before(self) -> None:
        section = {key: value for key, value in self.MANIFEST["oudex_flow"].items() if not key.startswith("main_")}
        self.assertEqual(drive_update.published_projects({"oudex_flow": section}), {})
        self.assertEqual(self.offered({"oudex_flow": section}, main=True), "N")

    def test_a_word_opens_its_project_for_good(self) -> None:
        nord, sud = projects.Project(projects.MAIN, "Any name"), projects.Project("01_Sud", "Sud")
        self.assertFalse(self.list.is_locked(nord))
        self.list.set_published(drive_update.published_projects(self.MANIFEST))
        self.assertNotIn("wordnord", self.list.file.read_text(encoding="utf-8"))
        for word in ("", "wordsud", "word"):
            self.assertFalse(self.list.open_with("NORD", word))
        self.assertTrue(self.list.open_with("NORD", " Word Nord "))
        again = projects.ProjectList(self.db_path)
        self.assertEqual((again.is_locked(nord), again.is_locked(sud)), (False, True))
        again.set_published({**again.published, "NORD": projects.word_mark("changed")})
        self.assertFalse(again.is_locked(nord))


class TranslationTests(unittest.TestCase):
    def test_every_icon_exists(self) -> None:
        source = Path(ui.__file__).read_text(encoding="utf-8")
        self.assertLessEqual(set(re.findall(r'\bicon\("(\w+)"', source)), set(icons.GLYPHS))

    def test_all_languages_have_the_same_keys(self) -> None:
        self.assertEqual(set(AR_STRINGS), set(EN_STRINGS))
        self.assertEqual(set(FR_STRINGS), set(EN_STRINGS))


class MainWindowTests(RepoTestCase):
    check_at_startup = staticmethod(ui.MainWindow.check_drive_updates_on_startup)

    def setUp(self) -> None:
        super().setUp()
        for number in (1, 2, 10):
            self.fiche(str(number), f"FN{number}")
        # Plain functions: PySide crashes when a QObject class holds MagicMock attributes.
        for target in (
            patch.object(ui, "get_db_path", return_value=self.db_path),
            patch.object(ui.MainWindow, "check_drive_updates_on_startup", lambda _self: None),
            patch.object(ui.MainWindow, "start_device_telemetry", lambda _self: None),
            patch.object(ui.MainWindow, "run_daily_backup", lambda _self: None),
            patch.object(ui.telemetry, "send_shutdown_event"),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.window = ui.MainWindow()
        self.addCleanup(self._destroy_window)
        self.table = self.window.tables["submitted"]
        # Select with setCurrentCell: from right to left, selectRow does nothing in a table that was never shown.

    def _destroy_window(self) -> None:
        # Destroy it now: windows left to interpreter shutdown outlive QApplication and crash.
        self.window.close()
        self.table = None
        shiboken6.delete(self.window)

    def codes(self) -> list[str]:
        return [self.table.item(r, 0).text() for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]

    def test_sorting_cycles_and_survives_refresh_and_search(self) -> None:
        self.table.cycle_sort(0)
        self.table.cycle_sort(0)
        self.assertEqual(self.codes(), ["10", "2", "1"])
        self.window.refresh_all()
        self.assertEqual(self.codes(), ["10", "2", "1"])
        self.window.search_edit.setText("article fn10")
        self.assertEqual(self.codes(), ["10"])
        self.table.cycle_sort(0)
        self.assertEqual(self.codes(), ["10"])
        self.window.search_edit.clear()
        self.assertEqual(self.codes(), ["1", "2", "10"])

    def add_project(self, *names: str) -> None:
        answers = iter(names)
        with patch.object(self.window, "_ask_project_name", lambda *_args: next(answers)):
            self.window.create_project()

    def test_two_projects_do_not_share_their_data(self) -> None:
        self.window.search_edit.setText("fn10")
        self.add_project("NORD", "SUD")
        self.assertEqual(self.window.project.name, "SUD")
        self.assertIn("SUD", self.window.windowTitle())
        self.assertEqual((self.codes(), self.window.search_edit.text()), ([], ""))
        self.window.repo.save_ref("77", "Only in SUD")
        self.window.switch_project(projects.MAIN)
        self.assertEqual((self.window.project.name, self.codes()), ("NORD", ["1", "2", "10"]))
        key = self.window.projects.items()[1].key
        self.window.switch_project(key)
        self.assertEqual(self.window.tables["all_articles"].rowCount(), 1)
        self.assertNotEqual(Path(self.window.repo.db_path).parent, self.folder)
        self.assertEqual(self.window.projects.current().key, key)

    def publish_projects(self) -> None:
        self.window.projects.set_published(drive_update.published_projects(ProjectTests.MANIFEST))
        self.window._refresh_projects()

    def answer(self, *words: str, choice: str = ""):
        """Type these words in the next project dialogs."""
        self.asked = []

        def run(dialog) -> int:
            self.asked.append([item.name for item in dialog.choices])
            if choice:
                dialog.list.setCurrentIndex(self.asked[-1].index(choice))
            for word in words:
                dialog.word.setText(word)
                dialog.accept()
                if dialog.result():
                    return 1
                self.assertTrue(dialog.message.text())
            return 0

        return patch.object(ui.ProjectDialog, "exec", run)

    def test_old_data_need_the_word_too_and_are_never_relabelled(self) -> None:
        self.assertFalse(self.window.ask_first_project())
        self.publish_projects()
        with self.answer("bad", "wordsud", choice="SUD"):
            self.assertTrue(self.window.ask_first_project())
        self.assertEqual(self.asked, [["NORD", "SUD"]])
        self.assertEqual((self.window.project.name, self.codes()), ("SUD", []))
        main = self.window.projects.items()[0]
        with self.answer("wordsud"):
            self.window.open_project(main)
        self.assertEqual(self.window.project.name, "SUD")
        with self.answer("wordnord"):
            self.window.open_project(main)
        self.assertEqual((self.window.project.name, self.codes()), ("NORD", ["1", "2", "10"]))
        with self.answer():
            self.window.open_project(self.window.projects.items()[1])
            self.assertFalse(self.window.ask_first_project())
        self.assertEqual((self.window.project.name, self.asked), ("SUD", []))

    def test_an_empty_computer_becomes_the_chosen_project(self) -> None:
        self.publish_projects()
        with patch.object(self.window.repo, "is_empty", return_value=True), self.answer("wordsud", choice="SUD"):
            self.assertTrue(self.window.ask_first_project())
        self.assertEqual([(item.key, item.name) for item in self.window.projects.items()], [(projects.MAIN, "SUD")])
        self.assertEqual(self.window._absent_projects(), ["NORD"])

    def test_without_the_word_the_program_closes_and_nothing_changes(self) -> None:
        self.publish_projects()
        self.window.show()
        with self.answer("bad"):
            self.assertTrue(self.window.ask_first_project())
        ui.QApplication.processEvents()
        self.assertFalse(self.window.isVisible())
        self.assertEqual((self.window.projects.opened, [item.key for item in self.window.projects.items()]), ([], [projects.MAIN]))

    def test_a_name_typed_by_hand_does_not_avoid_the_word(self) -> None:
        self.publish_projects()
        with self.answer("wordnord"):
            self.window.ask_first_project()
        with self.answer("bad"):
            self.add_project("sud")
            with patch.object(self.window, "_ask_project_name", lambda *_args: "SUD"):
                self.window.rename_project()
        self.assertEqual([item.name for item in self.window.projects.items()], ["NORD"])

    def test_a_project_that_does_not_open_leaves_the_present_one(self) -> None:
        self.add_project("NORD", "SUD")
        self.window.switch_project(projects.MAIN)
        key = self.window.projects.items()[1].key
        Path(self.window.projects.path(key)).write_bytes(b"not a database" * 100)
        box = FakeMessageBox()
        with patch.object(ui, "QMessageBox", box):
            self.window.switch_project(key)
        self.assertEqual([kind for kind, _message in box.shown], ["warning"])
        self.assertEqual((self.window.project.key, self.codes()), (projects.MAIN, ["1", "2", "10"]))

    def test_a_late_answer_about_another_project_is_not_applied(self) -> None:
        self.add_project("NORD", "SUD")
        self.window.switch_project(projects.MAIN)
        asked, dialogs, tasks = [], [], []

        class Task(ui.BackgroundTask):
            def start(self) -> None:
                tasks.append(self)

            def isRunning(self) -> bool:
                return True

        def check(_path, project="", main=False, opened=()):
            asked.append(project)
            return {"status": "available", "data_update": True}

        def dialog(*_args, **kwargs):
            dialogs.append(kwargs["project"].name)
            return type("Dialog", (), {"exec": lambda _self: False})()

        with (
            patch.object(ui, "BackgroundTask", Task),
            patch.object(ui.MainWindow, "check_drive_updates_on_startup", self.check_at_startup),
            patch.object(drive_update, "check_updates", check),
            patch.object(ui, "DriveDatabaseUpdateDialog", dialog),
            patch.object(ui.telemetry, "queue_update_event", lambda *_args, **_kwargs: None),
        ):
            self.window.check_drive_updates_on_startup()
            self.window.switch_project(self.window.projects.items()[1].key)
            tasks[0]._run()   # asked for NORD, answered now
            self.assertEqual(dialogs, [])
            tasks[1]._run()   # asked again, for SUD
        self.assertEqual((asked, dialogs), (["NORD", "SUD"], ["SUD"]))

    def test_refresh_keeps_selection(self) -> None:
        self.table.setCurrentCell(1, 0)
        before = self.table.current_row_context().item_id
        self.window.refresh_all()
        self.assertEqual(self.table.current_row_context().item_id, before)

    def test_delete_asks_first_and_saves_a_backup(self) -> None:
        self.window.tables["all_articles"].setCurrentCell(0, 0)
        box = FakeMessageBox(QMessageBox.StandardButton.No)
        with patch.object(ui, "QMessageBox", box):
            self.window.delete_selected("all_articles")
            self.assertEqual([kind for kind, _message in box.shown], ["question"])
            self.assertEqual(self.window.tables["all_articles"].rowCount(), 3)
            box.answer = QMessageBox.StandardButton.Yes
            self.window.delete_selected("all_articles")
        self.assertEqual(self.window.tables["all_articles"].rowCount(), 2)
        self.assertEqual(len(list((self.folder / "Backups").glob("Oudex_Flow_Before_Delete_*.db"))), 1)

    def test_nothing_is_deleted_when_the_backup_fails(self) -> None:
        self.window.tables["all_articles"].setCurrentCell(0, 0)
        box, failure = FakeMessageBox(), OSError("disk full")

        def fail(*_args) -> None:
            raise failure

        with patch.object(ui, "QMessageBox", box), patch.object(backups, "safety_backup", fail):
            self.window.delete_selected("all_articles")
        failure.__traceback__ = None   # it refers to the window
        self.assertEqual([kind for kind, _message in box.shown], ["question", "warning"])
        self.assertEqual(self.window.tables["all_articles"].rowCount(), 3)

    def test_export_to_an_open_file_reports_it(self) -> None:
        def locked(*_args) -> None:
            raise PermissionError("locked")

        box = FakeMessageBox()
        with patch.object(ui, "QMessageBox", box):
            self.window._export(locked, str(self.folder / "x.xlsx"))
        self.assertEqual(box.shown, [("warning", self.window.t("file_locked"))])

    def test_row_buttons_follow_the_selection(self) -> None:
        def enabled() -> set[str]:
            return {name for name, button in self.window.row_buttons.items() if button.isEnabled()}

        self.window.tabs_widget.setCurrentIndex(TAB_ORDER.index("submitted"))
        self.assertEqual(enabled(), set())
        self.table.setCurrentCell(0, 0)
        self.assertEqual(enabled(), {"process", "attachments", "edit", "delete"})
        self.assertIn("(3)", self.window.tabs_widget.tabText(TAB_ORDER.index("submitted")))

    def test_the_toolbar_names_the_documents_of_the_selection(self) -> None:
        window, label = self.window, self.window.documents_label
        window.tabs_widget.setCurrentIndex(TAB_ORDER.index("submitted"))
        self.assertEqual("", label.text())
        self.table.setCurrentCell(0, 0)
        self.assertIn(window.t("attachments_no_file"), label.text())
        fiche_id = self.table.row_context(0).fiche_id
        store = attachments.AttachmentStore(window.repo.db_path)
        for kind in (attachments.RETURN_NOTE, attachments.SHEET):
            source = self.folder / f"{kind}.pdf"
            source.write_text(kind, encoding="utf-8")
            store.add(window.repo, fiche_id, kind, source)
        window.refresh_all()
        self.assertEqual([attachments.SHEET, attachments.RETURN_NOTE], re.findall('href="([^"]+)"', label.text()))
        opened = []
        with patch.object(ui, "open_document", lambda _store, item: opened.append(item.filename)):
            window.open_documents_of_kind(attachments.SHEET)
        self.assertEqual(["sheet.pdf"], opened)
        with patch.object(ui.MainWindow, "open_attachments_dialog", lambda _self, row: opened.append(row.fiche_id)):
            source.write_text("second", encoding="utf-8")
            store.add(window.repo, fiche_id, attachments.SHEET, source)
            window.open_documents_of_kind(attachments.SHEET)
        self.assertEqual(fiche_id, opened[-1])
        self.table.clearSelection()
        self.assertEqual("", label.text())

    def test_the_guide_opens_in_the_language_of_the_interface(self) -> None:
        opened: list[str] = []

        class Services:
            @staticmethod
            def openUrl(url) -> bool:
                opened.append(Path(url.toLocalFile()).name)
                return True

        with patch.object(ui, "QDesktopServices", Services), patch.object(ui, "QMessageBox", FakeMessageBox()):
            for language in ("ar", "fr", "en"):
                self.window.translator.set_language(language)
                self.window.guide_button.click()
        self.assertEqual(opened, [USER_GUIDES[language] for language in ("ar", "fr", "en")])

    def test_background_results_arrive_on_the_main_thread(self) -> None:
        seen = []
        task = ui.BackgroundTask(lambda _p: threading.get_ident(), self.window)
        task.succeeded.connect(lambda worker: seen.append((worker, threading.get_ident())))
        task.start()
        deadline = time.monotonic() + 5
        while not seen and time.monotonic() < deadline:
            self.app.processEvents()
        worker, receiver = seen[0]
        self.assertNotEqual(worker, receiver)
        self.assertEqual(receiver, threading.get_ident())

    def test_arabic_dialogs_keep_day_first_dates(self) -> None:
        self.addCleanup(ui.install_qt_translation, "en")
        self.window.translator.set_language("ar")
        self.window.apply_language()
        ui.install_qt_translation("ar")
        dialog = ui.LogisticsDialog(self.repo, self.window.translator, 1, self.window)
        self.assertEqual(dialog.departure_date.date_edit.displayFormat(), "dd/MM/yyyy")

    def test_every_language_can_be_applied(self) -> None:
        for language, direction in (("fr", Qt.LayoutDirection.LeftToRight), ("ar", Qt.LayoutDirection.RightToLeft)):
            self.window.translator.set_language(language)
            self.window.apply_language()
            self.assertEqual(self.window.layoutDirection(), direction)


if __name__ == "__main__":
    unittest.main()
