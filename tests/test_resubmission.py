from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QDialog, QTabWidget, QToolButton, QWidget

from oudex_dossierflow import drive_update
from oudex_dossierflow import telemetry
from oudex_dossierflow.constants import APP_VERSION, TAB_ORDER
from oudex_dossierflow.database import DashboardRow, DossierFlowRepository
from oudex_dossierflow.i18n import Translator
from oudex_dossierflow.ui import CreateFicheDialog, EditDialog, LogisticsDialog, OrderDialog, ScrollableTabBar, STAT_TAB_TARGETS, StatusDialog
from oudex_dossierflow.utils import clean_oudex_filename
from datetime import datetime


class TabNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_hidden_tab_navigation_uses_compact_professional_buttons(self) -> None:
        tabs = QTabWidget()
        bar = ScrollableTabBar()
        tabs.setTabBar(bar)
        bar.setExpanding(False)
        bar.setUsesScrollButtons(True)
        bar.set_navigation_tooltips("Previous tabs", "Next tabs")
        for index in range(12):
            tabs.addTab(QWidget(), f"Long tab title {index}")

        tabs.resize(320, 180)
        tabs.show()
        self.app.processEvents()
        bar._refresh_navigation_buttons()

        buttons = {
            button.objectName(): button
            for button in bar.findChildren(QToolButton)
            if button.objectName() in {"ScrollLeftButton", "ScrollRightButton"}
        }
        self.assertEqual(set(buttons), {"ScrollLeftButton", "ScrollRightButton"})
        for button in buttons.values():
            self.assertTrue(button.property("tabNavigation"))
            self.assertEqual(button.size().width(), 28)
            self.assertEqual(button.size().height(), 28)
            self.assertTrue(button.toolTip())
        tabs.close()


class RejectedResubmissionTests(unittest.TestCase):
    def setUp(self) -> None:
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = handle.name
        handle.close()
        self.repo = DossierFlowRepository(self.db_path)

    def tearDown(self) -> None:
        self.repo.close()
        try:
            os.remove(self.db_path)
        except OSError:
            pass

    def test_resubmission_creates_new_fiche_and_keeps_rejected_history(self) -> None:
        ref_id = self.repo.save_ref("903", "Porte coupe-feu")
        rejected_id = self.repo.create_fiche("FN14", ref_id, "Porte coupe-feu", "01", "2026-04-01", "B-001")
        self.repo.save_status_update(
            rejected_id,
            "01",
            "rejected_c",
            "2026-04-10",
            "Correction technique demandee",
            None,
            True,
        )

        available_after_rejection = {int(row["id"]) for row in self.repo.fetch_available_refs()}
        self.assertIn(ref_id, available_after_rejection)

        new_id = self.repo.resubmit_rejected_fiche(rejected_id, "02", "2026-05-06", "B-002")

        old = self.repo.get_fiche(rejected_id)
        new = self.repo.get_fiche(new_id)
        self.assertIsNotNone(old)
        self.assertIsNotNone(new)
        self.assertEqual(int(old["stage"]), 2)
        self.assertEqual(int(new["stage"]), 1)
        self.assertEqual(new["fn_code"], "FN14")
        self.assertEqual(new["ref_id"], ref_id)
        self.assertEqual(new["revision"], "02")
        self.assertEqual(new["date_envoi"], "2026-05-06")
        self.assertEqual(new["ref_bordereau"], "B-002")

        history = self.repo.fetch_history(new_id)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["revision"], "01")
        self.assertEqual(self.repo.normalize_status_code(history[0]["statut_old"]), "rejected_c")

        snapshot = self.repo.get_dashboard_snapshot()
        all_article = next(row for row in snapshot.tabs["all_articles"] if row.ref_id == ref_id)
        self.assertEqual(all_article.fiche_id, new_id)
        self.assertEqual(all_article.values[-1], "status_in_progress")
        in_progress_row = next(row for row in snapshot.tabs["in_progress"] if row.fiche_id == new_id)
        self.assertEqual(in_progress_row.values[0], "903")
        # Sent again: no longer counted as rejected, still among the submitted files.
        self.assertNotIn(rejected_id, {row.fiche_id for row in snapshot.tabs["rejected"]})
        self.assertIn(rejected_id, {row.fiche_id for row in snapshot.tabs["submitted"]})
        self.assertIn(new_id, {row.fiche_id for row in snapshot.tabs["in_progress"]})
        self.assertNotIn(ref_id, {int(row["id"]) for row in self.repo.fetch_available_refs()})

    def test_operational_tabs_start_with_code_article(self) -> None:
        progress_ref = self.repo.save_ref("100", "Progress article")
        progress_id = self.repo.create_fiche("FN100", progress_ref, "Progress article", "01", "2026-04-01", "B-100")

        rejected_ref = self.repo.save_ref("101", "Rejected article")
        rejected_id = self.repo.create_fiche("FN101", rejected_ref, "Rejected article", "01", "2026-04-01", "B-101")
        self.repo.save_status_update(rejected_id, "01", "rejected_c", "2026-04-05", "Refus", None, True)

        not_ordered_ref = self.repo.save_ref("102", "Not ordered article")
        not_ordered_id = self.repo.create_fiche("FN102", not_ordered_ref, "Not ordered article", "01", "2026-04-01", "B-102")
        self.repo.save_status_update(not_ordered_id, "01", "approved_a", "2026-04-05", "", None, True)

        ordered_ref = self.repo.save_ref("103", "Ordered article")
        ordered_id = self.repo.create_fiche("FN103", ordered_ref, "Ordered article", "01", "2026-04-01", "B-103")
        self.repo.save_status_update(ordered_id, "01", "approved_a", "2026-04-05", "", "2026-04-06", False)

        shipped_ref = self.repo.save_ref("104", "Shipped article")
        shipped_id = self.repo.create_fiche("FN104", shipped_ref, "Shipped article", "01", "2026-04-01", "B-104")
        self.repo.save_status_update(shipped_id, "01", "approved_a", "2026-04-05", "", "2026-04-06", False)
        self.repo.save_shipment(shipped_id, None, "MSCU1234567", "MSC", "2026-04-07", "2026-04-10", None, None, "")

        snapshot = self.repo.get_dashboard_snapshot()
        expected = {
            "in_progress": (progress_id, "100"),
            "rejected": (rejected_id, "101"),
            "not_ordered": (not_ordered_id, "102"),
            "ordered": (ordered_id, "103"),
            "shipped": (shipped_id, "104"),
        }
        for tab_id, (fiche_id, code_ref) in expected.items():
            row = next(item for item in snapshot.tabs[tab_id] if item.fiche_id == fiche_id)
            self.assertEqual(row.values[0], code_ref)

    def test_legacy_unique_fn_schema_is_migrated_for_resubmissions(self) -> None:
        self.repo.close()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            DROP TABLE IF EXISTS fiches;
            DROP TABLE IF EXISTS ref;
            CREATE TABLE ref (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_ref TEXT,
                designation TEXT,
                remarques TEXT
            );
            CREATE TABLE fiches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fn_code TEXT UNIQUE,
                revision TEXT DEFAULT '01',
                ref_id INTEGER,
                designation_snap TEXT,
                date_envoi TEXT,
                ref_bordereau TEXT,
                date_retour TEXT,
                statut TEXT,
                motif TEXT,
                date_commande TEXT,
                container_num TEXT,
                date_expedition TEXT,
                date_arrivee_port TEXT,
                date_eta TEXT,
                date_site TEXT,
                navire TEXT,
                stage INTEGER DEFAULT 1
            );
            """
        )
        conn.commit()
        conn.close()

        self.repo = DossierFlowRepository(self.db_path)
        ref_id = self.repo.save_ref("904", "Douche")
        rejected_id = self.repo.create_fiche("FN15", ref_id, "Douche", "01", "2026-04-01", "B-010")
        self.repo.save_status_update(rejected_id, "01", "rejected_c", "2026-04-10", "Refus", None, True)
        new_id = self.repo.resubmit_rejected_fiche(rejected_id, "02", "2026-05-06", "B-011")
        self.assertNotEqual(rejected_id, new_id)
        self.assertEqual(self.repo.get_fiche(new_id)["fn_code"], "FN15")

    def test_new_app_cleans_bridge_update_notice_row(self) -> None:
        self.repo.close()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            DROP TABLE IF EXISTS ref;
            CREATE TABLE ref (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_ref TEXT,
                designation TEXT,
                remarques TEXT
            );
            INSERT INTO ref (code_ref, designation, remarques)
            VALUES ('000-MAJ-OUDEX-FLOW', 'TELECHARGER LA MISE A JOUR', 'LIEN DE TELECHARGEMENT');
            """
        )
        conn.commit()
        conn.close()

        self.repo = DossierFlowRepository(self.db_path)
        self.repo.cur.execute("SELECT COUNT(*) AS cnt FROM ref WHERE code_ref='000-MAJ-OUDEX-FLOW'")
        self.assertEqual(int(self.repo.cur.fetchone()["cnt"]), 0)


class EditDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = handle.name
        handle.close()
        self.repo = DossierFlowRepository(self.db_path)
        self.translator = Translator("fr")

    def tearDown(self) -> None:
        self.repo.close()
        try:
            os.remove(self.db_path)
        except OSError:
            pass

    def test_ref_edit_updates_code_article(self) -> None:
        ref_id = self.repo.save_ref("ART-001", "Article initial", "Note")
        row = DashboardRow(ref_id, "ref", "not_started", [], ref_id=ref_id)
        dialog = EditDialog(self.repo, self.translator, row)

        self.assertEqual(dialog.code_ref_edit.text(), "ART-001")
        dialog.code_ref_edit.setText("ART-001-B")
        dialog.ref_designation_edit.setText("Article modifie")
        dialog.accept()

        ref = self.repo.get_ref(ref_id)
        self.assertEqual(ref["code_ref"], "ART-001-B")
        self.assertEqual(ref["designation"], "Article modifie")

    def test_fiche_edit_updates_linked_code_article(self) -> None:
        ref_id = self.repo.save_ref("ART-002", "Article fiche")
        fiche_id = self.repo.create_fiche("FN-002", ref_id, "Article fiche", "01", "2026-07-28", "B-002")
        row = DashboardRow(fiche_id, "fiche", "in_progress", [], ref_id=ref_id, fiche_id=fiche_id)
        dialog = EditDialog(self.repo, self.translator, row)

        self.assertEqual(dialog.code_ref_edit.text(), "ART-002")
        dialog.code_ref_edit.setText("ART-002-B")
        dialog.fn_edit.setText("FN-002-B")
        dialog.designation_edit.setText("Article fiche modifie")
        dialog.accept()

        ref = self.repo.get_ref(ref_id)
        fiche = self.repo.get_fiche(fiche_id)
        self.assertEqual(ref["code_ref"], "ART-002-B")
        self.assertEqual(fiche["fn_code"], "FN-002-B")
        self.assertEqual(fiche["designation_snap"], "Article fiche modifie")

    def test_repository_rejects_duplicate_code_article(self) -> None:
        first_ref_id = self.repo.save_ref("ART-003", "Premier article")
        second_ref_id = self.repo.save_ref("ART-004", "Deuxieme article")

        with self.assertRaisesRegex(sqlite3.IntegrityError, "duplicate_ref"):
            self.repo.update_ref_identity(second_ref_id, "art-003", "Deuxieme article", "")

        self.assertEqual(self.repo.get_ref(first_ref_id)["code_ref"], "ART-003")
        self.assertEqual(self.repo.get_ref(second_ref_id)["code_ref"], "ART-004")

    def test_edit_can_correct_bordereaux_response_and_cancel_order(self) -> None:
        ref_id = self.repo.save_ref("ART-005", "Equipement commande")
        fiche_id = self.repo.create_fiche(
            "FN-005",
            ref_id,
            "Equipement commande",
            "01",
            "2026-07-01",
            "BE-001",
        )
        self.repo.save_status_update(
            fiche_id,
            "01",
            "approved_a",
            "2026-07-04",
            "",
            "2026-07-10",
            False,
        )

        snapshot = self.repo.get_dashboard_snapshot()
        ordered_row = next(row for row in snapshot.tabs["ordered"] if row.fiche_id == fiche_id)
        order_dialog = OrderDialog(self.repo, self.translator, fiche_id)
        self.assertFalse(order_dialog.clear_check.isChecked())
        self.assertEqual(order_dialog.date_edit.date(), QDate(2026, 7, 10))

        dialog = EditDialog(self.repo, self.translator, ordered_row)
        self.assertEqual(dialog.sent_bordereau_edit.text(), "BE-001")
        self.assertTrue(dialog.response_received_check.isChecked())
        self.assertTrue(dialog.order_confirmed_check.isChecked())
        dialog.sent_date_edit.setDate(QDate(2026, 7, 2))
        dialog.sent_bordereau_edit.setText("BE-002")
        dialog.response_received_check.setChecked(True)
        dialog.response_date_edit.setDate(QDate(2026, 7, 5))
        dialog.response_bordereau_edit.setText("BR-002")
        dialog.order_confirmed_check.setChecked(False)
        dialog.accept()

        fiche = self.repo.get_fiche(fiche_id)
        self.assertEqual(fiche["date_envoi"], "2026-07-02")
        self.assertEqual(fiche["ref_bordereau"], "BE-002")
        self.assertEqual(fiche["date_retour"], "2026-07-05")
        self.assertEqual(fiche["ref_bordereau_retour"], "BR-002")
        self.assertIsNone(fiche["date_commande"])
        self.assertEqual(int(fiche["stage"]), 3)

        updated_snapshot = self.repo.get_dashboard_snapshot()
        self.assertNotIn(fiche_id, {row.fiche_id for row in updated_snapshot.tabs["ordered"]})
        self.assertIn(fiche_id, {row.fiche_id for row in updated_snapshot.tabs["not_ordered"]})
        cleared_order_dialog = OrderDialog(self.repo, self.translator, fiche_id)
        self.assertTrue(cleared_order_dialog.clear_check.isChecked())

    def test_creation_and_status_dialog_save_bordereaux(self) -> None:
        ref_id = self.repo.save_ref("ART-006", "Equipement suivi")
        create_dialog = CreateFicheDialog(self.repo, self.translator, ref_id)
        create_dialog.fn_combo.setCurrentText("FN-006")
        create_dialog.sent_date.setDate(QDate(2026, 7, 3))
        create_dialog.sent_bordereau_edit.setText("BE-006")
        create_dialog.accept()

        self.repo.cur.execute("SELECT id FROM fiches WHERE ref_id=?", (ref_id,))
        fiche_id = int(self.repo.cur.fetchone()["id"])
        fiche = self.repo.get_fiche(fiche_id)
        self.assertEqual(fiche["ref_bordereau"], "BE-006")

        status_dialog = StatusDialog(self.repo, self.translator, fiche_id)
        status_dialog.decision_combo.setCurrentIndex(status_dialog.decision_combo.findData("approved_a"))
        status_dialog.return_date.setDate(QDate(2026, 7, 8))
        status_dialog.response_bordereau_edit.setText("BR-006")
        status_dialog.not_yet_check.setChecked(True)
        status_dialog.accept()

        updated = self.repo.get_fiche(fiche_id)
        self.assertEqual(updated["date_retour"], "2026-07-08")
        self.assertEqual(updated["ref_bordereau_retour"], "BR-006")
        self.assertIsNone(updated["date_commande"])


class TelemetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        open(self.db_path, "wb").close()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_device_id_is_stable_per_database_folder(self) -> None:
        first = telemetry.device_id(self.db_path)
        second = telemetry.device_id(self.db_path)
        self.assertTrue(first)
        self.assertEqual(first, second)

    def test_remote_telemetry_config_uses_manifest_webhook(self) -> None:
        original_fetch_json = drive_update.fetch_json
        original_cache = dict(telemetry._REMOTE_CONFIG_CACHE)
        telemetry._REMOTE_CONFIG_CACHE["loaded_at"] = 0.0
        telemetry._REMOTE_CONFIG_CACHE["config"] = None

        def fake_fetch_json(_url: str, timeout: int = 12):
            return {
                "telemetry": {
                    "enabled": True,
                    "webhook_url": "https://script.google.com/example",
                    "token": "token",
                    "heartbeat_interval_hours": 2,
                }
            }

        try:
            drive_update.fetch_json = fake_fetch_json
            with patch.object(drive_update, "update_manifest_url", return_value="https://example.com/manifest.json"):
                config = telemetry.telemetry_config(self.db_path, allow_remote=True)
        finally:
            drive_update.fetch_json = original_fetch_json
            telemetry._REMOTE_CONFIG_CACHE.clear()
            telemetry._REMOTE_CONFIG_CACHE.update(original_cache)

        self.assertTrue(config["enabled"])
        self.assertEqual(config["source"], "remote")
        self.assertEqual(config["webhook_url"], "https://script.google.com/example")
        self.assertEqual(config["heartbeat_interval_hours"], 2)

    def test_telemetry_payload_includes_clean_sheet_columns(self) -> None:
        payload = telemetry._base_payload(self.db_path)
        payload["event"] = "app_closed"
        payload["session_duration_text"] = "2m 10s"
        display = telemetry._with_display_columns(payload)

        for key in (
            "Appareil",
            "Date",
            "Heure",
            "Action",
            "Version",
            "Fichier DB Complet",
            "Fichier DB - only",
            "Fichier DB - 7 jours",
            "Duree session",
        ):
            self.assertIn(key, display)
        self.assertEqual(display["Action"], "Fermeture")
        self.assertEqual(display["Version"], APP_VERSION)
        self.assertEqual(display["Duree session"], "2m 10s")


class LogisticsDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.db_path = handle.name
        handle.close()
        self.repo = DossierFlowRepository(self.db_path)

    def tearDown(self) -> None:
        self.repo.close()
        try:
            os.remove(self.db_path)
        except OSError:
            pass

    def test_save_shipment_accepts_dialog_and_inserts_container(self) -> None:
        ref_id = self.repo.save_ref("908", "Reservoir")
        fiche_id = self.repo.create_fiche("FN20", ref_id, "Reservoir", "01", "2026-05-01", "B-001")
        self.repo.save_status_update(fiche_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)

        dialog = LogisticsDialog(self.repo, Translator("fr"), fiche_id)
        try:
            dialog.container_edit.setText("MSCU1234567")
            dialog.carrier_combo.setCurrentText("MSC")
            dialog.save_current_shipment()
            self.app.processEvents()
            rows = self.repo.fetch_shipments(fiche_id)
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertEqual([row["container_num"] for row in rows], ["MSCU1234567"])
        finally:
            dialog.close()

    def test_transit_and_delivered_have_dedicated_tabs(self) -> None:
        transit_ref = self.repo.save_ref("911", "Equipement en transit")
        transit_id = self.repo.create_fiche("FN23", transit_ref, "Equipement en transit", "01", "2026-05-01", "B-004")
        self.repo.save_status_update(transit_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)
        self.repo.save_shipment(transit_id, None, "MSCU1111111", "MSC", "2026-05-10", "2026-05-20", None, None, "")

        delivered_ref = self.repo.save_ref("912", "Equipement livre")
        delivered_id = self.repo.create_fiche("FN24", delivered_ref, "Equipement livre", "01", "2026-05-01", "B-005")
        self.repo.save_status_update(delivered_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)
        self.repo.save_shipment(delivered_id, None, "MSCU2222222", "MSC", "2026-05-10", "2026-05-20", "2026-05-18", "2026-05-22", "")

        snapshot = self.repo.get_dashboard_snapshot()
        self.assertEqual(snapshot.stats["en_transit"], 1)
        self.assertEqual(snapshot.stats["livre_site"], 1)
        self.assertEqual({row.fiche_id for row in snapshot.tabs["in_transit"]}, {transit_id})
        self.assertEqual({row.fiche_id for row in snapshot.tabs["delivered"]}, {delivered_id})
        self.assertTrue(set(STAT_TAB_TARGETS.values()).issubset(set(TAB_ORDER)))

    def test_opening_existing_shipment_file_starts_in_add_mode(self) -> None:
        ref_id = self.repo.save_ref("910", "Reservoir SNDE")
        fiche_id = self.repo.create_fiche("FN22", ref_id, "Reservoir SNDE", "01", "2026-05-01", "B-003")
        self.repo.save_status_update(fiche_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)
        self.repo.save_shipment(
            fiche_id,
            None,
            "MSCU1234567",
            "MSC",
            "2026-05-10",
            "2026-05-20",
            None,
            None,
            "",
        )

        dialog = LogisticsDialog(self.repo, Translator("fr"), fiche_id)
        try:
            self.app.processEvents()
            self.assertTrue(dialog.add_mode)
            self.assertIsNone(dialog.selected_shipment_id)
            dialog.container_edit.setText("CMAU7654321")
            dialog.carrier_combo.setCurrentText("MSC")
            dialog.save_current_shipment()
            self.app.processEvents()

            rows = self.repo.fetch_shipments(fiche_id)
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertEqual([row["container_num"] for row in rows], ["MSCU1234567", "CMAU7654321"])
        finally:
            dialog.close()

    def test_changed_container_on_selected_shipment_creates_second_row(self) -> None:
        ref_id = self.repo.save_ref("909", "Reservoir SNDE")
        fiche_id = self.repo.create_fiche("FN21", ref_id, "Reservoir SNDE", "01", "2026-05-01", "B-002")
        self.repo.save_status_update(fiche_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)
        first_id = self.repo.save_shipment(
            fiche_id,
            None,
            "MSCU1234567",
            "MSC",
            "2026-05-10",
            "2026-05-20",
            None,
            None,
            "",
        )

        dialog = LogisticsDialog(self.repo, Translator("fr"), fiche_id)
        try:
            dialog.refresh_shipments(first_id)
            self.app.processEvents()
            self.assertEqual(dialog.selected_shipment_id, first_id)
            dialog.container_edit.setText("CMAU7654321")
            dialog.save_current_shipment()
            self.app.processEvents()

            rows = self.repo.fetch_shipments(fiche_id)
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
            self.assertEqual([row["container_num"] for row in rows], ["MSCU1234567", "CMAU7654321"])
        finally:
            dialog.close()

    def test_broken_fiches_unique_old_foreign_key_is_repaired(self) -> None:
        self.repo.close()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            DROP TABLE IF EXISTS shipments;
            DROP TABLE IF EXISTS history_log;
            DROP TABLE IF EXISTS fiches;
            DROP TABLE IF EXISTS ref;
            CREATE TABLE ref (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code_ref TEXT,
                designation TEXT,
                remarques TEXT
            );
            CREATE TABLE fiches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fn_code TEXT,
                revision TEXT DEFAULT '01',
                ref_id INTEGER,
                designation_snap TEXT,
                date_envoi TEXT,
                ref_bordereau TEXT,
                date_retour TEXT,
                statut TEXT,
                motif TEXT,
                date_commande TEXT,
                container_num TEXT,
                date_expedition TEXT,
                date_arrivee_port TEXT,
                date_eta TEXT,
                date_site TEXT,
                navire TEXT,
                stage INTEGER DEFAULT 1
            );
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
                FOREIGN KEY(fiche_id) REFERENCES "fiches_unique_old"(id) ON DELETE CASCADE
            );
            CREATE TABLE history_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fiche_id INTEGER,
                revision TEXT,
                date_action TEXT,
                statut_old TEXT,
                motif_old TEXT,
                date_retour_old TEXT,
                FOREIGN KEY(fiche_id) REFERENCES "fiches_unique_old"(id) ON DELETE CASCADE
            );
            """
        )
        conn.commit()
        conn.close()

        self.repo = DossierFlowRepository(self.db_path)
        ref_id = self.repo.save_ref("911", "Pompe")
        fiche_id = self.repo.create_fiche("FN23", ref_id, "Pompe", "01", "2026-05-01", "B-004")
        self.repo.save_status_update(fiche_id, "01", "approved_a", "2026-05-02", "", "2026-05-03", False)
        self.repo.save_shipment(fiche_id, None, "MSCU1234567", "MSC", "2026-05-10", "2026-05-20", None, None, "")

        rows = self.repo.fetch_shipments(fiche_id)
        self.assertEqual([row["container_num"] for row in rows], ["MSCU1234567"])
        fk_targets = [row["table"] for row in self.repo.cur.execute("PRAGMA foreign_key_list(shipments)").fetchall()]
        self.assertEqual(fk_targets, ["fiches"])


class DriveUpdateTests(unittest.TestCase):
    def test_extract_drive_file_id_from_url_or_raw_id(self) -> None:
        raw = "1EXAMPLE-id_0EXAMPLE-id_012345678"
        self.assertEqual(drive_update._extract_drive_file_id(raw), raw)
        self.assertEqual(drive_update._extract_drive_file_id(f"https://drive.google.com/uc?export=download&id={raw}"), raw)
        self.assertEqual(drive_update._extract_drive_file_id(f"https://drive.google.com/file/d/{raw}/view"), raw)

    def test_manifest_database_info_reads_dossierflow_section_only(self) -> None:
        manifest = {
            "data_db_only": {"drive_file_id": "OUDEX_DB", "version": "2026-06-07-01H37"},
            "oudex_dossierflow": {
                "data_db_only": {
                    "drive_file_id": "DOSSIERFLOW_DB",
                    "version": "2026-06-09-00H00",
                    "filename": "Oudex_DossierFlow.db",
                }
            },
        }
        info = drive_update.manifest_database_info(manifest)
        self.assertEqual(info["drive_file_id"], "DOSSIERFLOW_DB")
        self.assertEqual(info["filename"], "Oudex_DossierFlow.db")

    def test_manifest_app_info_reads_oudex_flow_section_only(self) -> None:
        manifest = {
            "app": {"drive_file_id": "OUDEX_APP", "version": "4.4.0"},
            "oudex_flow": {
                "app": {
                    "drive_file_id": "FLOW_APP",
                    "version": "2.3.0",
                    "filename": "Oudex Flow Setup.exe",
                }
            },
        }
        info = drive_update.manifest_app_info(manifest)
        self.assertEqual(info["drive_file_id"], "FLOW_APP")
        self.assertEqual(info["filename"], "Oudex Flow Setup.exe")

    def test_manifest_sections_are_merged_for_flow_aliases(self) -> None:
        manifest = {
            "oudex_dossierflow": {
                "data_db_only": {"drive_file_id": "DOSSIERFLOW_DB", "version": "2026-06-09-00H00"}
            },
            "oudex_flow": {
                "app": {"drive_file_id": "FLOW_APP", "version": "2.3.0"}
            },
        }
        self.assertEqual(drive_update.manifest_database_info(manifest)["drive_file_id"], "DOSSIERFLOW_DB")
        self.assertEqual(drive_update.manifest_app_info(manifest)["drive_file_id"], "FLOW_APP")

    def test_manifest_database_info_ignores_top_level_oudex_data(self) -> None:
        manifest = {"data_db_only": {"drive_file_id": "OUDEX_DB", "version": "2026-06-07-01H37"}}
        self.assertEqual(drive_update.manifest_database_info(manifest), {})

    def test_is_newer_version_supports_date_like_versions(self) -> None:
        self.assertTrue(drive_update.is_newer_version("2026-06-09-01H00", "2026-06-07-01H37"))
        self.assertFalse(drive_update.is_newer_version("2026-06-07-01H37", "2026-06-09-01H00"))


class FilenameTests(unittest.TestCase):
    def test_export_filenames_use_readable_titles_date_and_extension(self) -> None:
        now = datetime(2026, 7, 28, 23, 45, 12)
        self.assertEqual(
            clean_oudex_filename("Database", "db", now),
            "Base de données Oudex Flow 28.07.2026.db",
        )
        self.assertEqual(
            clean_oudex_filename("Export Excel", ".xlsx", now),
            "État équipement 28.07.2026.xlsx",
        )
        self.assertEqual(
            clean_oudex_filename("Report", ".docx", now),
            "État équipement 28.07.2026.docx",
        )


if __name__ == "__main__":
    unittest.main()
