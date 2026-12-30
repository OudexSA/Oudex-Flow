"""The window of a remark, and the correction of what was typed wrongly."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from test_v450 import FakeMessageBox, RepoTestCase

from oudex_dossierflow import ui
from oudex_dossierflow.database import DashboardRow


class CorrectionTests(RepoTestCase):
    def dialog(self, tab: str, fiche_id: int) -> ui.EditDialog:
        row = next(row for row in self.repo.get_dashboard_snapshot().tabs[tab] if row.fiche_id == fiche_id)
        return ui.EditDialog(self.repo, self.translator, row)

    def refused(self, dialog: ui.EditDialog) -> str:
        box = FakeMessageBox()
        with patch.object(ui, "QMessageBox", box):
            dialog.accept()
        self.assertEqual(0, dialog.result())
        return box.shown[0][1]

    def test_everything_can_be_corrected_from_the_list_of_articles(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        dialog = self.dialog("all_articles", fiche_id)
        dialog.remarks_edit.setPlainText("First line\nSecond line")
        dialog.revision_combo.setCurrentText("02")
        dialog.sent_bordereau_edit.setText("B-9")
        dialog.decision_combo.setCurrentIndex(dialog.decision_combo.findData("approved_b"))
        dialog.response_bordereau_edit.setText("R-9")
        dialog.reason_edit.setPlainText("Colour to confirm")
        dialog.accept()
        fiche = self.repo.get_fiche(fiche_id)
        self.assertEqual(
            ("02", "B-9", "approved_b", "R-9", "Colour to confirm", 3, None),
            tuple(fiche[key] for key in ("revision", "ref_bordereau", "statut", "ref_bordereau_retour", "motif", "stage", "date_commande")),
        )
        self.assertTrue(fiche["date_retour"])
        self.assertEqual("First line\nSecond line", self.repo.get_ref(fiche["ref_id"])["remarques"])
        self.assertEqual([], self.repo.fetch_history(fiche_id))   # a correction is not a step

        dialog = self.dialog("reservations", fiche_id)
        dialog.decision_combo.setCurrentIndex(dialog.decision_combo.findData("in_progress"))
        dialog.accept()
        fiche = self.repo.get_fiche(fiche_id)
        self.assertEqual((1, "", None, None), (fiche["stage"], fiche["motif"], fiche["date_retour"], fiche["date_commande"]))

    def test_the_wheel_changes_no_field(self) -> None:
        dialog = self.dialog("all_articles", self.fiche("101", "FN01"))
        for field in (dialog.decision_combo, dialog.revision_combo, dialog.sent_date_edit.date_edit):
            before = field.currentIndex() if isinstance(field, ui.QComboBox) else field.date()
            event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
            self.app.sendEvent(field, event)
            self.assertEqual(before, field.currentIndex() if isinstance(field, ui.QComboBox) else field.date())

    def test_saving_without_a_change_changes_nothing(self) -> None:
        fiche_id = self.fiche("N/A", "FN01", stage=3)
        self.repo.cur.execute("INSERT INTO ref (code_ref, designation) VALUES ('N/A', 'Two\nlines')")
        second = int(self.repo.cur.lastrowid)
        self.repo.cur.execute("INSERT INTO fiches (ref_id, fn_code, designation_snap, stage, statut) VALUES (?, '', 'Two\nlines', 1, 'in_progress')", (second,))
        self.repo.commit()
        self.repo.save_shipment(fiche_id, None, "ABCD1234567", "", "2026-01-10", None, None, None, "")

        def everything() -> list[tuple]:
            return [tuple(value or "" for value in row) for table in ("ref", "fiches", "shipments") for row in self.repo.cur.execute(f"SELECT * FROM {table}")]

        before = everything()
        for rows in self.repo.get_dashboard_snapshot().tabs.values():
            for row in rows:
                dialog = ui.EditDialog(self.repo, self.translator, row)
                dialog.accept()
                self.assertEqual(1, dialog.result())
                self.assertEqual(before, everything())

    def test_what_a_correction_must_not_break(self) -> None:
        first = self.fiche("101", "FN01")
        self.repo.save_status_update(first, "01", "rejected_c", "2026-01-05", "Too small", None, True, "R1")
        second = self.repo.resubmit_rejected_fiche(first, "02", "2026-01-10", "B2")
        dialog = self.dialog("submitted", first)
        dialog.decision_combo.setCurrentIndex(dialog.decision_combo.findData("approved_a"))
        self.assertEqual(self.translator.t("newer_submission_exists"), self.refused(dialog))
        dialog = self.dialog("submitted", first)
        dialog.revision_combo.setCurrentText("02")
        self.assertEqual(self.translator.t("revision_taken"), self.refused(dialog))
        # The copy of the first submission in the history of the second follows its correction.
        dialog = self.dialog("submitted", first)
        dialog.reason_edit.setPlainText("Too large")
        dialog.response_date_edit.setDate(ui.parse_db_date("2026-01-06"))
        dialog.accept()
        entry = self.repo.fetch_history(second)[0]
        self.assertEqual(("01", "rejected_c", "Too large", "2026-01-06"), (entry["revision"], entry["statut_old"], entry["motif_old"], entry["date_action"]))

        shipped = self.fiche("102", "FN02", stage=3)
        self.repo.save_shipment(shipped, None, "ABCD1234567", "", "2026-01-10", None, None, None, "")
        dialog = self.dialog("shipped", shipped)
        self.assertFalse(dialog.order_confirmed_check.isEnabled())
        dialog.order_date_edit.setDate(ui.parse_db_date("2026-01-08"))
        dialog.accept()
        self.assertEqual(("2026-01-08", 4), (self.repo.get_fiche(shipped)["date_commande"], self.repo.get_fiche(shipped)["stage"]))
        dialog = self.dialog("shipped", shipped)
        dialog.decision_combo.setCurrentIndex(dialog.decision_combo.findData("rejected_c"))
        dialog.reason_edit.setPlainText("No")
        self.assertEqual(self.translator.t("fiche_has_shipments"), self.refused(dialog))

    def test_a_line_of_the_history_can_be_corrected(self) -> None:
        fiche_id = self.fiche("101", "FN01")
        self.repo.save_status_update(fiche_id, "02", "in_progress", None, "", None, True)
        dialog = ui.StatusDialog(self.repo, self.translator, fiche_id)
        self.assertFalse(dialog.edit_history_button.isEnabled())
        dialog.history_table.selectRow(0)
        self.assertTrue(dialog.edit_history_button.isEnabled())
        entry = ui.HistoryDialog(self.repo, self.translator, self.repo.fetch_history(fiche_id)[0])
        entry.decision_combo.setCurrentIndex(entry.decision_combo.findData("rejected_c"))
        entry.date_edit.setDate(ui.parse_db_date("2026-01-04"))
        entry.reason_edit.setPlainText("Wrong voltage")
        entry.accept()
        dialog.refresh_history()
        self.assertEqual(["01", "04/01/2026", "Wrong voltage"], [dialog.history_table.item(0, column).text() for column in (0, 2, 3)])

    def test_a_click_on_a_remark_shows_it_whole(self) -> None:
        table = ui.DataTable()
        table.set_headers(self.translator, ["code_ref", "designation", "remarks"])
        table.populate(self.translator, [
            DashboardRow(1, "ref", "", ["1", "Pump", "A long remark"], ref_id=1), DashboardRow(2, "ref", "", ["2", "Fan", ""], ref_id=2),
        ], {})
        shown = []
        table.note_clicked.connect(lambda column, row: shown.append((column, row.item_id)))
        for place in ((0, 1), (1, 2), (0, 2)):
            table.itemClicked.emit(table.item(*place))
        self.assertEqual([("remarks", 1)], shown)

        fiche_id = self.fiche("102", "FN02", stage=3)
        for number in range(1, 6):
            self.repo.save_shipment(fiche_id, None, f"ABCD000000{number}", "", "2026-01-10", None, None, None, f"Remark {number}")
        notes = self.repo.shipment_notes(fiche_id)
        self.assertTrue(all(f"ABCD000000{number}\nRemark {number}" in notes for number in range(1, 6)))


if __name__ == "__main__":
    unittest.main()
