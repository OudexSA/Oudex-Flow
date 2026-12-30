"""The documents of the files: their own database, shared dispatch notes, publication."""
from __future__ import annotations

import os
import shutil
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_v450 import FakeMessageBox, RepoTestCase

from oudex_dossierflow import attachments, drive_update, ui
from oudex_dossierflow.attachments import ANSWER, RETURN_NOTE, SENT_NOTE, SHEET, AttachmentStore
from oudex_dossierflow.database import DossierFlowRepository


class AttachmentTests(RepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.store = AttachmentStore(self.db_path)

    def document(self, name: str = "sheet.pdf", text: str = "content") -> Path:
        path = self.folder / "in" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def names(self, fiche_id: int, repo: DossierFlowRepository | None = None, store: AttachmentStore | None = None) -> list[str]:
        return [item.filename for item in (store or self.store).for_fiche(repo or self.repo, fiche_id)]

    def counts(self) -> dict[int, int]:
        return {fiche_id: len(items) for fiche_id, items in self.store._shown(self.repo).items()}

    def number(self, fiche_id: int, column: str, value: str) -> None:
        self.repo.cur.execute(f"UPDATE fiches SET {column}=? WHERE id=?", (value, fiche_id))
        self.repo.commit()

    def other_computer(self, name: str = "other") -> tuple[DossierFlowRepository, AttachmentStore]:
        folder = self.folder / name
        folder.mkdir()
        self.repo.backup_database(str(folder / "test.db"))
        repo = DossierFlowRepository(str(folder / "test.db"))
        self.addCleanup(repo.close)
        return repo, AttachmentStore(repo.db_path)

    def test_nothing_is_made_before_the_first_document(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        self.assertEqual(([], {}), (self.names(fiche_id), self.counts()))
        self.assertFalse(self.store.path.exists())

    def test_a_document_is_kept_whole_and_out_of_the_project_database(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        source = self.document(text="x" * 300_000)
        self.store.add(self.repo, fiche_id, SHEET, source)
        content = source.read_bytes()
        source.unlink()
        item = self.store.for_fiche(self.repo, fiche_id)[0]
        self.assertEqual((SHEET, "sheet.pdf", 300_000, "01", False), (item.kind, item.filename, item.size, item.revision, item.shared))
        opened = self.store.copy_to_open(item)
        self.assertEqual(content, opened.read_bytes())
        self.assertEqual(opened, self.store.copy_to_open(item))   # a second time, although the copy is read-only
        attachments.forget_opened()
        self.assertFalse(opened.exists())
        self.assertLess(os.path.getsize(self.db_path), 200_000)

    def test_a_dispatch_note_is_shown_with_every_file_of_its_number(self) -> None:
        first, second, third = (self.fiche(str(code), f"FN{code}") for code in (101, 102, 103))
        self.number(first, "ref_bordereau", "058/DT/2026")
        self.number(second, "ref_bordereau", "058-dt-2026")
        self.number(third, "ref_bordereau", "059/DT/2026")
        self.store.add(self.repo, first, SENT_NOTE, self.document("note.pdf"))
        self.store.add(self.repo, first, SHEET, self.document("sheet.pdf", "sheet"))
        self.assertEqual(["sheet.pdf", "note.pdf"], self.names(first))
        self.assertEqual(["note.pdf"], self.names(second))
        self.assertTrue(self.store.for_fiche(self.repo, second)[0].shared)
        self.assertEqual([], self.names(third))
        self.assertEqual({first: 2, second: 1}, self.counts())
        with self.assertRaisesRegex(ValueError, "attachment_exists"):
            self.store.add(self.repo, second, SENT_NOTE, self.document("again.pdf"))
        # The number was wrong: the note stays with its file, and follows the corrected number.
        self.number(first, "ref_bordereau", "059/DT/2026")
        self.assertEqual([["sheet.pdf", "note.pdf"], [], ["note.pdf"]], [self.names(item) for item in (first, second, third)])
        # The other files keep it when the one it was attached to is deleted.
        self.number(first, "ref_bordereau", "058/DT/2026")
        self.repo.delete_fiches([first])
        self.assertEqual(["note.pdf"], self.names(second))

    def test_an_empty_number_is_shared_with_nobody(self) -> None:
        first, second = self.fiche("101", "FN01"), self.fiche("102", "FN02")
        self.store.add(self.repo, first, RETURN_NOTE, self.document())
        self.assertEqual([1, 0], [len(self.names(item)) for item in (first, second)])

    def test_the_other_submissions_of_the_article_are_shown_too(self) -> None:
        first = self.fiche("101", "FN01")
        self.store.add(self.repo, first, SHEET, self.document("old.pdf", "old"))
        self.repo.save_status_update(first, "01", "rejected_c", "2026-01-05", "Too small", None, True, "R1")
        second = self.repo.resubmit_rejected_fiche(first, "02", "2026-01-10", "B2")
        self.store.add(self.repo, second, SHEET, self.document("new.pdf", "new"))
        self.assertEqual([("new.pdf", "02"), ("old.pdf", "01")], [(item.filename, item.revision) for item in self.store.for_fiche(self.repo, second)])

    def test_only_documents_are_accepted(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        for name, text, error in (("a.exe", "MZ", "type_refused"), ("a.pdf.lnk", "x", "type_refused"), ("a.docm", "x", "type_refused"), ("a.pdf", "", "empty")):
            with self.assertRaisesRegex(ValueError, f"attachment_{error}"):
                self.store.add(self.repo, fiche_id, SHEET, self.document(name, text))
        # Not from another computer either, whatever its database says.
        self.store.add(self.repo, fiche_id, SHEET, self.document())
        with closing(sqlite3.connect(self.store.path)) as conn, conn:
            conn.execute("UPDATE attachments SET filename='..\\..\\run.exe'")
        with self.assertRaisesRegex(ValueError, "attachment_type_refused"):
            self.store.copy_to_open(self.store.for_fiche(self.repo, fiche_id)[0])
        self.assertEqual(["evil.pdf", "_CON.pdf", "a_b.pdf"], [attachments.safe_filename(name) for name in ("..\\../evil.pdf", "CON.pdf", "a:b.pdf")])

    def test_files_keep_their_name_through_restores(self) -> None:
        first = self.fiche("101", "FN01")
        backup = self.folder / "backup.db"
        self.repo.backup_database(str(backup))
        lost = self.fiche("102", "FN02")
        self.store.add(self.repo, lost, SHEET, self.document("lost.pdf"))
        self.repo.restore_database(str(backup))
        again = self.fiche("103", "FN03")
        self.assertEqual(lost, again)   # the same id for another file: its documents must not follow
        self.assertEqual([[], []], [self.names(first), self.names(again)])

    def test_an_older_database_gets_the_same_names_everywhere(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        self.repo.cur.execute("DROP TRIGGER fiches_uid")
        self.repo.cur.execute("ALTER TABLE fiches DROP COLUMN uid")
        self.repo.commit()
        repo, _store = self.other_computer()
        self.repo.reopen()
        self.assertEqual([f"f{fiche_id}"] * 2, [item.get_fiche(fiche_id)["uid"] for item in (self.repo, repo)])

    def test_publication_and_merge(self) -> None:
        first, second = self.fiche("101", "FN01"), self.fiche("102", "FN02")
        with self.assertRaisesRegex(ValueError, "attachments_none"):
            self.store.publish(self.repo, self.folder / "published.db")
        kept = self.store.add(self.repo, first, SHEET, self.document("a.pdf", "a"))
        removed = self.store.add(self.repo, first, ANSWER, self.document("b.pdf", "b" * 50_000))
        repo, store = self.other_computer()
        self.store.add(self.repo, second, SHEET, self.document("secret.pdf", "deleted-file-content"))
        self.repo.delete_fiches([second])
        published = self.folder / "published.db"
        self.assertEqual(2, self.store.publish(self.repo, published))
        self.assertNotIn(b"deleted-file-content", published.read_bytes())

        store.add(repo, first, SHEET, self.document("mine.pdf", "mine"))
        self.assertEqual(2, store.merge(published, published=True))
        self.assertEqual(0, store.merge(published, published=True))
        self.assertEqual({"a.pdf", "b.pdf", "mine.pdf"}, set(self.names(first, repo, store)))
        self.store.delete([removed])
        self.store.change_kind(self.repo, kept, ANSWER)
        self.store.publish(self.repo, published)
        store.merge(published, published=True)
        self.assertEqual({("a.pdf", ANSWER), ("mine.pdf", SHEET)}, {(item.filename, item.kind) for item in store.for_fiche(repo, first)})
        # What was added here stays here, even when an older publication comes back.
        self.assertEqual(0, self.store.merge(published, published=True))
        self.assertEqual(["a.pdf"], self.names(first))

        with self.assertRaisesRegex(ValueError, "invalid_attachments"):
            store.merge(self.db_path, published=False)
        with self.assertRaisesRegex(ValueError, "backup_same_file"):
            self.store.publish(self.repo, self.store.path)

    def test_each_project_receives_its_own_documents(self) -> None:
        entry = {"version": "2026-12-30-10H00", "drive_file_id": "a" * 30, "filename": "x.db"}
        section = {"main_project": "NORD", "attachments": entry, "projects": {"SUD": {"data_db_only": entry}}}
        manifest = {"oudex_flow": section}
        for project, main, expected in (("NORD", True, entry), ("", True, entry), ("SUD", False, {}), ("OTHER", False, {})):
            self.assertEqual(expected, drive_update.manifest_attachments_info(manifest, project, main=main))
        with patch.object(drive_update, "update_manifest_url", return_value="https://example.test/x"), \
                patch.object(drive_update, "github_repository", return_value=""), patch.object(drive_update, "fetch_json", return_value=manifest):
            result = drive_update.check_updates(self.db_path, project="NORD", main=True)
            self.assertEqual(("available", True, False), (result["status"], result["files_update"], result["data_update"]))
            fiche_id = self.fiche("101", "FN01")
            self.store.add(self.repo, fiche_id, SHEET, self.document())
            published = self.folder / "published.db"
            self.store.publish(self.repo, published)
            repo, store = self.other_computer()
            with patch.object(drive_update, "download_drive_file", side_effect=lambda _id, target, **_: shutil.copy(published, target)):
                with self.assertRaises(ValueError):
                    drive_update.update_attachments(repo.db_path, {**entry, "sha256": "0" * 64})
                self.assertEqual([], self.names(fiche_id, repo, store))
                self.assertEqual(1, drive_update.update_attachments(repo.db_path, {**entry, "sha256": drive_update.sha256_file(published)}))
            self.assertEqual(["sheet.pdf"], self.names(fiche_id, repo, store))
            self.assertEqual("up_to_date", drive_update.check_updates(repo.db_path, project="NORD", main=True)["status"])

    def test_the_window(self) -> None:
        first, second = self.fiche("101", "FN01"), self.fiche("102", "FN02")   # both with the number B
        dialog = ui.AttachmentsDialog(self.repo, self.translator, first, "101")
        self.assertFalse(dialog.open_button.isEnabled())
        box = FakeMessageBox()
        with patch.object(ui, "QMessageBox", box):
            dialog.add_files([str(self.document("a.pdf")), str(self.document("bad.exe"))])
            self.assertEqual(1, len(box.shown))   # the good one is kept, the other is named
            self.assertIn("bad.exe", box.shown[0][1])
            dialog.table.selectRow(0)
            dialog.change_kind(SENT_NOTE)
            self.assertEqual(["a.pdf"], self.names(second))
            dialog.table.selectRow(0)
            dialog.delete_selected()
        self.assertIn(self.translator.t("attachment_confirm_shared"), box.shown[-1][1])
        self.assertEqual((0, []), (dialog.table.rowCount(), self.names(second)))
        dialog.kind_combo.setCurrentIndex(dialog.kind_combo.findData(SENT_NOTE))
        self.assertIn("(2)", dialog.hint_label.text())

    def test_the_update_window_stays_for_the_second_update(self) -> None:
        entry = {"version": "2026-12-30-10H00", "drive_file_id": "a" * 30}
        result = {"status": "available", "data_update": True, "data_info": entry, "files_update": True, "files_info": entry, "files_configured": True}
        dialog = ui.DriveDatabaseUpdateDialog(self.repo, self.translator, initial_result=result)
        self.assertTrue(dialog.apply_button.isEnabled() and dialog.files_button.isEnabled())
        with patch.object(ui, "QMessageBox", FakeMessageBox()):
            dialog._on_files_applied(3)
            self.assertEqual((0, True, False, True), (dialog.result(), dialog.changed, dialog.files_button.isEnabled(), dialog.apply_button.isEnabled()))
            with patch.object(drive_update, "apply_downloaded_database", return_value="x"), patch.object(ui.telemetry, "queue_update_event"):
                dialog._on_database_downloaded("x.db")
        self.assertEqual(1, dialog.result())


if __name__ == "__main__":
    unittest.main()
