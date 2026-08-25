from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_testing import BattfeedHttpClient, TestProfile  # noqa: E402
from hybrid_testing.service import create_stub_server  # noqa: E402


class LocalBattfeedApiStubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store_path = Path(self.temporary_directory.name) / "profiles.json"
        self.server = create_stub_server("127.0.0.1", 0, self.store_path)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.server.server_address
        self.client = BattfeedHttpClient(f"http://{host}:{port}")

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary_directory.cleanup()

    def test_client_and_service_round_trip(self) -> None:
        profile = TestProfile(
            profile_id="candidate-001",
            requirement="voltage sensitivity",
            durations_second=[60.0],
            currents_ampere=[-1.0],
            objective_value=0.8,
            objective_direction="maximize",
        )

        self.assertEqual(self.client.health()["profile_count"], 0)
        self.assertEqual(self.client.store_profile(profile), profile)
        self.assertEqual(self.client.list_profiles("voltage sensitivity"), [profile])
        self.assertEqual(self.client.health()["profile_count"], 1)
        self.assertTrue(self.store_path.exists())

    def test_store_updates_existing_profile_id(self) -> None:
        first = TestProfile(
            profile_id="candidate-001",
            requirement="voltage sensitivity",
            durations_second=[60.0],
            currents_ampere=[-1.0],
            objective_value=0.8,
        )
        updated = TestProfile(
            profile_id="candidate-001",
            requirement="voltage sensitivity",
            durations_second=[90.0],
            currents_ampere=[-1.2],
            objective_value=0.6,
        )

        self.client.store_profile(first)
        self.client.store_profile(updated)

        self.assertEqual(self.client.list_profiles("voltage sensitivity"), [updated])
        self.assertEqual(self.client.health()["profile_count"], 1)


if __name__ == "__main__":
    unittest.main()
