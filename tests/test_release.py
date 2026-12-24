"""What is published, and the manifest shared with Oudex."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import make_release  # noqa: E402


class ReleaseTests(unittest.TestCase):
    def test_no_private_value_or_data_is_published(self) -> None:
        files = make_release.sources(ROOT, private=False)
        self.assertIn(PurePosixPath("OudexFlow.py"), files)
        self.assertEqual([path for path in files if ".private." in path.name or path.suffix in {".db", ".xlsx", ".docx"}], [])
        self.assertEqual(make_release.leaks(ROOT, files, make_release.private_values(ROOT)), [])

    def test_only_the_program_of_oudex_flow_changes_in_the_shared_manifest(self) -> None:
        published = {
            "product": "Oudex",
            "app": {"version": "4.7.0", "drive_file_id": "OUDEX", "sha256": "1"},
            "oudex_dossierflow": {"data_db_only": {"drive_file_id": "DB"}},
            "oudex_flow": {"app": {"version": "4.4.5", "drive_file_id": "FLOW"}, "other": 1},
            "telemetry": {"token": "secret"},
        }
        with tempfile.TemporaryDirectory() as folder:
            installer = Path(folder) / "Oudex Flow Setup.exe"
            installer.write_bytes(b"MZ")
            result = make_release.updated_manifest(published, installer, "4.5.0", "notes")
        self.assertEqual({key: value for key, value in result.items() if key != "oudex_flow"}, {key: value for key, value in published.items() if key != "oudex_flow"})
        self.assertEqual(result["oudex_flow"]["other"], 1)
        self.assertEqual(result["oudex_flow"]["app"]["drive_file_id"], "FLOW")
        self.assertEqual(result["oudex_flow"]["app"]["version"], "4.5.0")
        self.assertEqual(len(result["oudex_flow"]["app"]["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
