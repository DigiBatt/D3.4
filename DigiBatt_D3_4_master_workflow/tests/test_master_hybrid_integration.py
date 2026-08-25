from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_testing import BattfeedHttpClient, TestProfile  # noqa: E402
from hybrid_testing.service import create_stub_server  # noqa: E402
from master import battfeed_profiles_stage  # noqa: E402


class MasterHybridIntegrationTests(unittest.TestCase):
    def test_master_retrieves_and_records_battfeed_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = create_stub_server("127.0.0.1", 0, root / "store.json")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                service_url = f"http://{host}:{port}"
                profile = TestProfile(
                    profile_id="historical-001",
                    requirement="voltage sensitivity",
                    durations_second=[60.0],
                    currents_ampere=[-1.0],
                    objective_value=0.8,
                    objective_direction="maximize",
                    source="battfeed-history",
                )
                BattfeedHttpClient(service_url).store_profile(profile)

                hybrid_path = root / "run" / "hybrid"
                hybrid_path.mkdir(parents=True)
                context = SimpleNamespace(
                    config={
                        "hybrid_testing": {
                            "service_url": service_url,
                            "timeout_second": 2.0,
                            "requirement": "voltage sensitivity",
                        }
                    },
                    paths=SimpleNamespace(hybrid=hybrid_path),
                    artefacts={},
                    values={},
                )

                artefacts, details = battfeed_profiles_stage(context)

                self.assertEqual(details["service_status"], "ok")
                self.assertEqual(details["profile_count"], 1)
                self.assertEqual(context.values["battfeed_historical_profiles"], [profile])
                self.assertEqual(artefacts, [hybrid_path / "battfeed_historical_profiles.json"])
                recorded = json.loads(artefacts[0].read_text(encoding="utf-8"))
                self.assertEqual(recorded["profiles"], [profile.to_payload()])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
