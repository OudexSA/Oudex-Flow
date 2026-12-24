"""The three user guides say the same things, with labels that exist, and are those of this version."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import make_user_guides  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from oudex_dossierflow.constants import APP_VERSION, USER_GUIDES  # noqa: E402


class GuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guides = {}
        for language in USER_GUIDES:
            guide = make_user_guides.Guide(language)
            guide.text = guide.html() + guide.cover()   # a label that does not exist stops here
            cls.guides[language] = guide

    def test_the_three_texts_have_the_same_shape_figures_and_labels(self) -> None:
        for language, guide in self.guides.items():
            for name in ("shape", "figures", "keys"):
                self.assertEqual(getattr(self.guides["en"], name), getattr(guide, name), f"{language}: {name}")

    def test_no_mark_of_the_texts_is_left(self) -> None:
        for language, guide in self.guides.items():
            for mark in ("[[", "{ref", "**", "`", "{version}"):
                self.assertNotIn(mark, guide.text.split("</style>", 1)[1], f"{language}: {mark}")

    def test_the_printed_guides_are_those_of_this_version(self) -> None:
        for language, name in USER_GUIDES.items():
            document = PdfReader(ROOT / "docs" / name)
            self.assertEqual(language, document.root_object["/Lang"])
            self.assertIn(APP_VERSION, document.pages[0].extract_text(), name)


if __name__ == "__main__":
    unittest.main()
