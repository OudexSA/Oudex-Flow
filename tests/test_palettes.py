"""The colours of the interface: the choice in the menu, and what stays readable with each set."""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from dataclasses import fields
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from oudex_dossierflow import palettes, ui
from oudex_dossierflow.i18n import AR_STRINGS, EN_STRINGS, FR_STRINGS


class Settings:
    """Stands for QSettings: the choice of the user of this computer must not change."""

    kept: dict[str, object] = {}

    def __init__(self, *_names: str) -> None:
        pass

    def value(self, name: str, default: object = None) -> object:
        return self.kept.get(name, default)

    def setValue(self, name: str, value: object) -> None:
        self.kept[name] = value


def contrast(first: str, second: str) -> float:
    def light(colour: str) -> float:
        parts = [int(colour[place:place + 2], 16) / 255 for place in (1, 3, 5)]
        red, green, blue = (part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    low, high = sorted((light(first), light(second)))
    return (high + 0.05) / (low + 0.05)


class PaletteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        Settings.kept = {}
        for module in (palettes, ui):
            patcher = patch.object(module, "QSettings", Settings)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(setattr, palettes.MANAGER, "name", palettes.MANAGER.name)
        palettes.MANAGER.name = palettes.DEFAULT

    def test_texts_are_readable_with_every_palette(self) -> None:
        for name, colours in palettes.PALETTES.items():
            surfaces = (colours.window, colours.card, colours.field, colours.row)
            pairs = [(getattr(colours, text), back) for text in ("text", "muted", "soft", "link", "web", "danger", "warning") for back in surfaces]
            pairs += [(colours.on_accent, back) for back in (colours.accent, colours.accent_hover, colours.accent_pressed)]
            pairs += [(colours.text, back) for back in (colours.button, colours.button_hover, colours.tab_on, colours.card_on, colours.danger_back)]
            pairs += [(colours.muted, colours.card_on), (colours.link, colours.button), (colours.menu, colours.button), (colours.head, colours.row)]
            pairs += [(colours.tab_text, colours.tab), (colours.on_selected, colours.selected), (colours.text, colours.tip)]
            for text, back in pairs:
                with self.subTest(palette=name, text=text, back=back):
                    self.assertGreaterEqual(contrast(text, back), 4.5)

    def test_every_palette_fills_the_style_sheet(self) -> None:
        for name, colours in palettes.PALETTES.items():
            palettes.MANAGER.name = name
            style = ui.app_stylesheet()
            self.assertIn(colours.window, style)
            self.assertNotIn("@", style)
            self.assertTrue(all(re.fullmatch("#[0-9A-F]{6}", getattr(colours, field.name)) for field in fields(colours) if field.name not in {"chevron", "check"}))
            for strings in (AR_STRINGS, EN_STRINGS, FR_STRINGS):
                self.assertIn(f"palette_{name}", strings)
            for picture in re.findall(r"url\(\"?([^)\"]+)", style):
                self.assertTrue(Path(picture).is_file(), picture)

    def test_the_choice_changes_the_open_window_and_is_kept(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        nothing = {name: lambda _self: None for name in ("ask_first_project", "run_daily_backup", "check_drive_updates_on_startup", "start_device_telemetry")}
        with patch.object(ui, "get_db_path", lambda: str(Path(folder.name) / "test.db")), patch.multiple(ui.MainWindow, **nothing):
            window = ui.MainWindow()
            self.addCleanup(shiboken6.delete, window)
            self.addCleanup(lambda: window.repo.close())
            window.repo.save_ref("1", "A very long name of an article " * 8)
            window.repo.save_ref("2", "Short")
            window.apply_language()
            window.resize(1366, 760)
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            self.app.processEvents()
            places = window.splitter.sizes()
            window.ref_code_edit.setText("FN-1")
            for name in ("rind", "morning", "classic", "night"):
                window.palette_actions[name].trigger()
                self.app.processEvents()
                self.assertEqual((1366, 760), (window.width(), window.height()))
                self.assertLessEqual(window.minimumSizeHint().width(), 1366)
                self.assertEqual(places, window.splitter.sizes())
                colours = palettes.PALETTES[name]
                self.assertEqual(name, palettes.PaletteManager().name)   # what the next start reads
                self.assertEqual([name], [key for key, action in window.palette_actions.items() if action.isChecked()])
                self.assertEqual(ui.app_stylesheet(), window.styleSheet())
                self.assertIn(colours.link, window.project_button.styleSheet())
                self.assertTrue(all(colours.card in card.styleSheet() for card in window.stat_cards.values()))
                self.assertEqual("FN-1", window.ref_code_edit.text())

    def test_icons_of_the_main_buttons_can_be_seen(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        nothing = {name: lambda _self: None for name in ("ask_first_project", "run_daily_backup", "check_drive_updates_on_startup", "start_device_telemetry")}
        with patch.object(ui, "get_db_path", lambda: str(Path(folder.name) / "test.db")), patch.multiple(ui.MainWindow, **nothing):
            window = ui.MainWindow()
            self.addCleanup(shiboken6.delete, window)
            self.addCleanup(lambda: window.repo.close())
            self.assertEqual({window.save_button}, {target for target, (_name, accent) in window._icons.items() if accent})
            window.refresh_telemetry_button({"enabled": True})
            self.assertEqual(window.t("telemetry_button_on"), window.telemetry_action.text())

    def test_a_deleted_widget_is_forgotten(self) -> None:
        label = QLabel()
        palettes.paint(label, "color: @text@;")
        shiboken6.delete(label)
        palettes.MANAGER.choose("morning")

    def test_an_unknown_choice_gives_the_default(self) -> None:
        Settings.kept = {palettes.SETTING: "removed"}
        self.assertEqual(palettes.DEFAULT, palettes.PaletteManager().name)
        self.assertEqual(palettes.DEFAULT, next(iter(palettes.PALETTES)))


if __name__ == "__main__":
    unittest.main()
