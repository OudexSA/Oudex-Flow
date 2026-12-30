"""The colours of the interface: four sets, chosen in the settings and kept for each Windows user.

A new colour is a field of ``Palette`` with a value in each set. The Excel, Word and PDF files do not
follow this choice, and neither do the colours of the states (``constants.py``).
"""
from __future__ import annotations

import re
import weakref
from dataclasses import dataclass

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid

from .constants import APP_ORG, APP_TITLE


@dataclass(frozen=True)
class Palette:
    # Surfaces
    window: str
    card: str
    card_on: str          # a figure of the top line, chosen or under the mouse
    field: str
    row: str              # every second row, and the headings of the tables
    tip: str
    button: str
    button_hover: str
    button_pressed: str
    button_off: str
    tab: str
    tab_on: str
    selected: str         # rows and texts
    arrow: str            # the two arrows beside the tabs
    arrow_hover: str
    arrow_pressed: str
    arrow_edge: str
    arrow_edge_hover: str
    arrow_edge_off: str
    danger_back: str
    veil: str             # thin lines drawn over any surface
    # Texts
    text: str
    tab_over: str         # a tab under the mouse
    menu: str
    muted: str
    soft: str
    tab_text: str
    head: str
    off: str
    icon_off: str
    link: str             # names and titles
    web: str              # what opens a document, blue as links are
    on_selected: str
    danger: str
    warning: str
    # Main buttons, and the borders of what is chosen
    accent: str
    accent_hover: str
    accent_pressed: str
    on_accent: str
    edge: str
    chevron: str          # the picture of the arrow of the lists
    check: str            # the tick, on the colour of the main buttons


NIGHT = Palette(
    window="#2A2826", card="#33302D", card_on="#46413B", field="#211F1D", row="#302D2A", tip="#171614",
    button="#423E39", button_hover="#4D4842", button_pressed="#2E2B28", button_off="#2E2C29", tab="#3C3834", tab_on="#5A5249", selected="#5A5249",
    arrow="#5A5249", arrow_hover="#6A6156", arrow_pressed="#403B36", arrow_edge="#B8A88F", arrow_edge_hover="#E9DDCB", arrow_edge_off="#57514A",
    danger_back="#5B2B2B", veil="#FFFFFF",
    text="#FAF7F2", tab_over="#F5EFE6", menu="#EFE8DD", muted="#BFB6AA", soft="#B0A79B", tab_text="#DDD4C8", head="#E0D6C8", off="#8C857B", icon_off="#787168", link="#EBDCC3", web="#7DB8FF",
    on_selected="#FFFFFF", danger="#F87171", warning="#FBBF24",
    accent="#EFE4D2", accent_hover="#FFF8EC", accent_pressed="#D9CBB4", on_accent="#1C1A18", edge="#EFE4D2", chevron="chevron.png", check="check_dark.png",
)
RIND = Palette(
    window="#0E1F16", card="#13291D", card_on="#214230", field="#0A1810", row="#183224", tip="#08160E",
    button="#214230", button_hover="#29503A", button_pressed="#13291D", button_off="#14281C", tab="#1A3626", tab_on="#2B5A3E", selected="#2B5A3E",
    arrow="#2B5A3E", arrow_hover="#356B4B", arrow_pressed="#183224", arrow_edge="#6FAF80", arrow_edge_hover="#A9DDB4", arrow_edge_off="#33503F",
    danger_back="#5B2733", veil="#FFFFFF",
    text="#F5ECDF", tab_over="#F5ECDF", menu="#E6EADC", muted="#A9B8A6", soft="#A9B8A6", tab_text="#D3DECF", head="#D3DECF", off="#7C8F7F", icon_off="#64786A", link="#EBCF9F", web="#8CC4FF",
    on_selected="#FFFFFF", danger="#F5A3AA", warning="#ECC76E",
    accent="#1F7A41", accent_hover="#23693D", accent_pressed="#155C30", on_accent="#FFFFFF", edge="#8BD09A", chevron="chevron.png", check="check_light.png",
)
MORNING = Palette(
    window="#F5EFE4", card="#FEFBF6", card_on="#F1E5D2", field="#FFFFFF", row="#F7F0E4", tip="#FFFFFF",
    button="#F1E8DA", button_hover="#E7DAC5", button_pressed="#DBCBB1", button_off="#F6F1E8", tab="#F1E8DA", tab_on="#E3D2B8", selected="#E8D9C0",
    arrow="#E3D2B8", arrow_hover="#D9C4A3", arrow_pressed="#CDB48E", arrow_edge="#A98C62", arrow_edge_hover="#7D5F3A", arrow_edge_off="#DDD2C2",
    danger_back="#F9DADA", veil="#000000",
    text="#1F1D1B", tab_over="#1F1D1B", menu="#2A2724", muted="#625A50", soft="#625A50", tab_text="#4A443D", head="#4A443D", off="#968C7F", icon_off="#B3A99B", link="#76562F", web="#1D5FBF",
    on_selected="#1F1D1B", danger="#B02A2A", warning="#7D4E00",
    accent="#7D5F3A", accent_hover="#6B5030", accent_pressed="#584127", on_accent="#FFFFFF", edge="#7D5F3A", chevron="chevron_dark.png", check="check_light.png",
)
CLASSIC = Palette(   # until Oudex Flow 1.1
    window="#1A2740", card="#1A2540", card_on="#22335A", field="#16233A", row="#1E2B47", tip="#0F1A2E",
    button="#253454", button_hover="#2A3B5F", button_pressed="#1E2A44", button_off="#1B2942", tab="#223252", tab_on="#27416D", selected="#173A63",
    arrow="#27416D", arrow_hover="#31527F", arrow_pressed="#1D3558", arrow_edge="#5D84B5", arrow_edge_hover="#8FB3E3", arrow_edge_off="#3B4F6B",
    danger_back="#5B2733", veil="#FFFFFF",
    text="#F3F6FB", tab_over="#F3F6FB", menu="#DCE7F5", muted="#A7B4C8", soft="#9AAAC0", tab_text="#C9D5E8", head="#C7D5EA", off="#71819A", icon_off="#64748B", link="#8FB3FF", web="#6FC3FF",
    on_selected="#FFFFFF", danger="#F87171", warning="#FBBF24",
    accent="#0F6CBD", accent_hover="#115EA3", accent_pressed="#0E538F", on_accent="#FFFFFF", edge="#0F6CBD", chevron="chevron.png", check="check_light.png",
)
PALETTES = {"night": NIGHT, "rind": RIND, "morning": MORNING, "classic": CLASSIC}   # as in the menu; the first is the default
DEFAULT = "night"
SETTING = "palette"


class PaletteManager:
    def __init__(self) -> None:
        name = str(QSettings(APP_ORG, APP_TITLE).value(SETTING, DEFAULT))
        self.name = name if name in PALETTES else DEFAULT
        self._painted: list[tuple[weakref.ref, str]] = []

    def choose(self, name: str) -> None:
        """Keep the choice, and paint again everything that is open."""
        QSettings(APP_ORG, APP_TITLE).setValue(SETTING, name)
        self.name = name
        self._painted = [(widget, style) for widget, style in self._painted if widget() is not None and isValid(widget())]
        for widget, style in self._painted:
            widget().setStyleSheet(filled(style))

    def paint(self, widget: QWidget, style: str) -> None:
        self._painted = [
            (other, kept) for other, kept in self._painted if other() is not None and other() is not widget and isValid(other())
        ]
        self._painted.append((weakref.ref(widget), style))
        widget.setStyleSheet(filled(style))


MANAGER = PaletteManager()


def current() -> Palette:
    return PALETTES[MANAGER.name]


def filled(style: str) -> str:
    """``@muted@`` becomes that colour, and ``@veil:0.16@`` the veil seen through."""
    palette = current()

    def colour(found: re.Match) -> str:
        value = getattr(palette, found[1])
        if found[2] is None:
            return value
        return "rgba({},{},{},{})".format(*(int(value[place:place + 2], 16) for place in (1, 3, 5)), found[2])

    return re.sub(r"@([a-z_]+)(?::([\d.]+))?@", colour, style)


def paint(widget: QWidget, style: str) -> None:
    """A style of its own for one widget. It follows the choice of the user."""
    MANAGER.paint(widget, style)
