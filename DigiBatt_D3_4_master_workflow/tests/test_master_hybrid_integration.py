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

from hybrid_testing import BattfeedHttpClient, TestProfile, TestStep  # noqa: E402
from hybrid_testing.service import create_stub_server  # noqa: E402
import master  # noqa: E402
from master import battfeed_profiles_stage, hybrid_selection_stage  # noqa: E402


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
                    protocol=[TestStep(1, "constant_current", -1.0, 60.0)],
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

    def test_master_selects_historical_profile_with_shared_doe_score(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            hybrid_path = root / "run" / "hybrid"
            doe_path = root / "run" / "doe"
            hybrid_path.mkdir(parents=True)
            doe_path.mkdir(parents=True)
            request_path = doe_path / "test_request.json"
            request_path.write_text(
                json.dumps(
                    {
                        "protocol": [
                            {
                                "sequence": 1,
                                "step_type": "constant_current",
                                "current_ampere": -0.5,
                                "duration_second": 30.0,
                                "current_sign_convention": "positive_charge_negative_discharge",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            historical = TestProfile(
                profile_id="historical-001",
                requirement="voltage sensitivity",
                protocol=[TestStep(1, "constant_current", -1.0, 60.0)],
                objective_value=None,
                objective_direction="maximize",
                source="battfeed-bdf",
            )
            context = SimpleNamespace(
                config={
                    "hybrid_testing": {"requirement": "voltage sensitivity"},
                    "doe": {},
                },
                paths=SimpleNamespace(hybrid=hybrid_path),
                artefacts={"test_request": request_path},
                values={
                    "battfeed_historical_profiles": [historical],
                    "doe_result": {
                        "fitness": {
                            "name": "sum of first-order Sobol indices",
                            "value": 0.8,
                        }
                    },
                },
                run_id="selection-test",
            )

            original_factory = master.make_profile_fitness
            master.make_profile_fitness = lambda config: lambda values: 0.9
            try:
                artefacts, details = hybrid_selection_stage(context)
            finally:
                master.make_profile_fitness = original_factory

            self.assertEqual(details["selected_source"], "historical")
            self.assertEqual(details["selected_profile_id"], "historical-001")
            self.assertEqual(artefacts, [hybrid_path / "selection_result.json"])
            recorded = json.loads(artefacts[0].read_text(encoding="utf-8"))
            self.assertEqual(recorded["decision"]["winning_objective"], 0.9)
            self.assertFalse(recorded["write_back"]["performed"])

    def test_master_posts_generated_winner_to_profile_service(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = create_stub_server("127.0.0.1", 0, root / "store.json")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                service_url = f"http://{host}:{port}"
                hybrid_path = root / "run" / "hybrid"
                doe_path = root / "run" / "doe"
                hybrid_path.mkdir(parents=True)
                doe_path.mkdir(parents=True)
                request_path = doe_path / "test_request.json"
                request_path.write_text(
                    json.dumps(
                        {
                            "protocol": [
                                {
                                    "sequence": 1,
                                    "step_type": "constant_current",
                                    "current_ampere": -0.5,
                                    "duration_second": 30.0,
                                    "current_sign_convention": (
                                        "positive_charge_negative_discharge"
                                    ),
                                }
                            ]
                        }
                    ),
                    encoding="utf-8",
                )
                context = SimpleNamespace(
                    config={
                        "hybrid_testing": {
                            "requirement": "voltage sensitivity",
                            "service_url": service_url,
                            "timeout_second": 2.0,
                            "write_back": True,
                        },
                        "doe": {},
                    },
                    paths=SimpleNamespace(hybrid=hybrid_path),
                    artefacts={"test_request": request_path},
                    values={
                        "battfeed_historical_profiles": [],
                        "doe_result": {
                            "fitness": {
                                "name": "sum of first-order Sobol indices",
                                "value": 0.8,
                            }
                        },
                    },
                    run_id="write-back-test",
                )

                original_factory = master.make_profile_fitness
                master.make_profile_fitness = lambda config: lambda values: 0.0
                try:
                    artefacts, details = hybrid_selection_stage(context)
                finally:
                    master.make_profile_fitness = original_factory

                self.assertTrue(details["write_back_performed"])
                stored = BattfeedHttpClient(service_url).list_profiles(
                    "voltage sensitivity"
                )
                self.assertEqual(len(stored), 1)
                self.assertEqual(
                    stored[0].profile_id,
                    "write-back-test-doe-candidate",
                )
                recorded = json.loads(artefacts[0].read_text(encoding="utf-8"))
                self.assertTrue(recorded["write_back"]["performed"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
