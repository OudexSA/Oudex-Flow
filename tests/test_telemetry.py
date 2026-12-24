from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oudex_dossierflow import telemetry


class TelemetryTests(unittest.TestCase):
    def test_event_identity_and_pending_deduplication(self) -> None:
        payload = {
            'product': 'Oudex Flow',
            'device_id': 'device-1',
            'machine_name': 'PC-1',
            'event_time_utc': '2026-07-11T10:00:00Z',
            'event': 'app_opened',
            'app_version': '4.4.2',
        }
        self.assertEqual(telemetry._event_id(payload), telemetry._event_id(dict(payload)))

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / 'oudex_flow.db'
            with patch.object(
                telemetry,
                'telemetry_state_path',
                return_value=Path(temp_dir) / 'telemetry_state.json',
            ):
                telemetry._enqueue_pending_event(db_path, payload)
                telemetry._enqueue_pending_event(db_path, dict(payload))
                state = telemetry.load_telemetry_state(db_path)
                self.assertEqual(1, len(state['pending_events']))


if __name__ == '__main__':
    unittest.main()
