"""The pictures of a user guide, with invented data and numbered marks.

usage: python tools/guide_pictures.py LANGUAGE FOLDER

Writes one PNG per window and ``pictures.json``: the size of each picture and the place of its marks,
in percent. The guide draws the marks itself, so they stay sharp. Started by tools/make_user_guides.py,
once per language. Nothing is read from the data of this computer, and the network is not used.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_SCALE_FACTOR"] = "1.5"   # sharp on paper
_data = tempfile.TemporaryDirectory(prefix="oudex_flow_pictures_", ignore_cleanup_errors=True)
os.environ["OUDEX_FLOW_DATA"] = _data.name
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_demo_database import fill  # noqa: E402
from PySide6.QtCore import QEventLoop, QPoint, QRect, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from oudex_dossierflow import attachments, drive_update, palettes, ui  # noqa: E402
from oudex_dossierflow.constants import APP_VERSION, TAB_ORDER  # noqa: E402
from oudex_dossierflow.database import DossierFlowRepository  # noqa: E402

WINDOW = (1366, 760)


class Camera:
    def __init__(self, language: str, folder: Path) -> None:
        self.folder, self.places = folder, {}
        folder.mkdir(parents=True, exist_ok=True)
        # The public edition: no private address in a published picture.
        drive_update.LOCAL_MANIFESTS = ("manifest.json",)
        for name in ("check_drive_updates_on_startup", "start_device_telemetry", "run_daily_backup"):
            setattr(ui.MainWindow, name, lambda _self: None)
        self.app = QApplication([])
        self.app.setStyle("Fusion")
        palettes.MANAGER.name = palettes.DEFAULT   # not the choice of whoever makes the guide
        self.window = ui.MainWindow()
        fill(self.window.repo, language)
        attach_documents(self.window.repo, folder)
        self.window.translator.set_language(language)
        ui.install_qt_translation(language)
        self.window.apply_language()
        self.window.resize(*WINDOW)
        self.show(self.window)

    def show(self, widget: QWidget) -> None:
        widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        widget.show()
        self.wait()

    @staticmethod
    def wait(milliseconds: int = 250) -> None:
        loop = QEventLoop()
        QTimer.singleShot(milliseconds, loop.quit)
        loop.exec()

    def take(self, name: str, root: QWidget, *marks: list[QWidget]) -> None:
        """Each mark is the area of the widgets that it explains."""
        self.wait()
        root.grab().save(str(self.folder / f"{name}.png"))
        width, height = root.width(), root.height()
        places = []
        for widgets in marks:
            area = QRect()
            for widget in widgets:
                area = area.united(QRect(widget.mapTo(root, QPoint(0, 0)), widget.size()))
            area = area.adjusted(-3, -3, 3, 3).intersected(root.rect())
            side = "right" if self.window.translator.is_rtl() else "left"
            places.append([
                round(100 * area.x() / width, 2),
                round(100 * area.y() / height, 2),
                round(100 * area.width() / width, 2),
                round(100 * area.height() / height, 2),
                side,
            ])
        self.places[name] = {"width": width, "height": height, "marks": places}

    def tab(self, name: str, row: int = 0) -> None:
        self.window.tabs_widget.setCurrentIndex(TAB_ORDER.index(name))
        self.wait(50)
        self.window.tables[name].setCurrentCell(row, 0)

    def close(self) -> None:
        self.window.close()
        (self.folder / "pictures.json").write_text(json.dumps(self.places), encoding="utf-8")


def attach_documents(repo: DossierFlowRepository, folder: Path) -> None:
    """Invented ones, on the first file that waits for an answer."""
    waiting = repo.conn.execute("SELECT id FROM fiches WHERE stage=1 ORDER BY id LIMIT 1").fetchone()["id"]
    code = repo.get_fiche(waiting)["fn_code"]
    for kind, name, size in ((attachments.SHEET, f"{code}_rev01.pdf", 1_800_000), (attachments.SENT_NOTE, "BE.pdf", 240_000), (attachments.OTHER, f"{code}.dwg", 640_000)):
        source = folder / name
        source.write_bytes(bytes(size))
        attachments.AttachmentStore(repo.db_path).add(repo, waiting, kind, source)
        source.unlink()


def fiche_id(window: ui.MainWindow, tab: str) -> int:
    row = window.tables[tab].row_context(0)
    return row.fiche_id or row.item_id


def main() -> int:
    camera = Camera(sys.argv[1], Path(sys.argv[2]))
    window = camera.window

    camera.tab("in_progress")
    camera.take(
        "main",
        window,
        [window.save_button, window.language_button],
        [window.documents_label],
        list(window.stat_cards.values()),
        [window.form_stack.parentWidget()],
        list(window.row_buttons.values()),
        [window.search_edit],
        [window.tabs_widget.tabBar()],
    )

    window.switch_mode("ref")
    panel = window.form_stack.parentWidget()
    camera.take("catalog", panel, [window.import_button], [window.ref_code_edit, window.ref_designation_edit], [window.add_ref_button])
    window.switch_mode("fiche")
    camera.take(
        "submit",
        panel,
        [window.available_ref_combo],
        [window.fn_combo, window.designation_edit, window.revision_combo],
        [window.sent_date_edit, window.bordereau_edit],
        [window.create_fiche_button],
    )

    status = ui.StatusDialog(window.repo, window.translator, fiche_id(window, "in_progress"), window)
    status.resize(620, 520)
    status.decision_combo.setCurrentIndex(status.decision_combo.findData("approved_b"))
    camera.show(status)
    camera.take(
        "decision",
        status,
        [status.revision_combo],
        [status.decision_combo],
        [status.return_date, status.response_bordereau_edit],
        [status.order_date, status.not_yet_check],
    )
    status.close()

    waiting = next(row for row in map(window.tables["in_progress"].row_context, range(window.tables["in_progress"].rowCount())) if row.values[1] == "FN09")
    documents = ui.AttachmentsDialog(window.repo, window.translator, waiting.fiche_id or waiting.item_id, " - ".join(waiting.values[:3]), window)
    documents.resize(820, 420)
    camera.show(documents)
    documents.table.selectRow(0)
    camera.take(
        "attachments",
        documents,
        [documents.kind_combo],
        [documents.add_button],
        [documents.table],
        [documents.open_button, documents.save_button, documents.kind_button, documents.delete_button],
    )
    documents.close()

    logistics = ui.LogisticsDialog(window.repo, window.translator, fiche_id(window, "in_transit"), window)
    logistics.resize(1080, 620)
    camera.show(logistics)
    camera.take(
        "containers",
        logistics,
        [logistics.table],
        [logistics.container_edit, logistics.carrier_combo],
        [logistics.departure_date, logistics.eta_date, logistics.port_date, logistics.site_date],
        [logistics.new_button, logistics.delete_button, logistics.update_button],
        [logistics.save_button],
    )
    logistics.close()

    camera.tab("in_transit", 1)
    camera.take("transit", window, [window.stat_cards["en_transit"]], [window.tables["in_transit"]], [window.late_label])

    update = ui.DriveDatabaseUpdateDialog(window.repo, window.translator, window)
    update.apply_update_result(
        {"status": "up_to_date", "app_configured": True, "remote_app_version": APP_VERSION, "notes": "-"}, notify=False
    )
    camera.show(update)
    camera.take("update", update, [update.check_button], [update.program_button], [update.apply_button], [update.files_button])
    update.close()

    camera.tab("all_articles")
    camera.take("overview", window)
    camera.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
