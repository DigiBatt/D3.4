from __future__ import annotations

import sys
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

from jsonschema import Draft202012Validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_testing import BattfeedHttpClient  # noqa: E402
from hybrid_testing.bdf_profiles import profile_from_bdf  # noqa: E402
from hybrid_testing.service import create_stub_server  # noqa: E402
from master import analyse_with_bdat  # noqa: E402


class BdfProfileTests(unittest.TestCase):
    def _identity(self) -> dict:
        return {
            "cell_name": "DemoCell",
            "cell_model": "Demo cell",
            "nominal_capacity_ah": 4.9,
            "minimum_voltage_volt": 2.5,
            "maximum_voltage_volt": 4.2,
        }

    def _write_bdf(self, directory: Path) -> Path:
        path = directory / "DIGIBATT__DemoCell__20260825_001.bdf.csv"
        path.write_text(
            "test_time_second,voltage_volt,current_ampere\n"
            "0,4.10,-1.0\n"
            "1,4.08,-1.0\n"
            "2,4.06,-1.0\n"
            "3,4.05,-1.0\n"
            "4,4.04,-1.0\n",
            encoding="utf-8",
        )
        return path

    def test_bdf_is_converted_to_current_steps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_bdf(Path(directory))
            profile = profile_from_bdf(
                path,
                "voltage sensitivity",
                self._identity(),
            )

        self.assertEqual(profile.profile_id, "DIGIBATT__DemoCell__20260825_001")
        self.assertEqual(len(profile.protocol), 1)
        self.assertEqual(profile.protocol[0].sequence, 1)
        self.assertEqual(profile.protocol[0].step_type, "constant_current")
        self.assertAlmostEqual(profile.protocol[0].current_ampere, -1.0)
        self.assertAlmostEqual(profile.protocol[0].duration_second, 4.0)
        self.assertEqual(
            profile.protocol[0].current_sign_convention,
            "positive_charge_negative_discharge",
        )
        self.assertIsNone(profile.objective_value)
        self.assertEqual(profile.source, "battfeed-bdf")

        schema = json.loads(
            (PROJECT_ROOT / "schemas" / "test_request.schema.json").read_text(
                encoding="utf-8"
            )
        )
        Draft202012Validator(schema["properties"]["protocol"]).validate(
            profile.to_payload()["protocol"]
        )

    def test_stub_returns_profiles_from_bdf_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_bdf(root)
            server = create_stub_server(
                "127.0.0.1",
                0,
                root / "generated_profiles.json",
                bdf_directory=root,
                bdf_requirement="voltage sensitivity",
                bdf_identity=self._identity(),
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                host, port = server.server_address
                client = BattfeedHttpClient(f"http://{host}:{port}")
                self.assertEqual(client.health()["bdf_profile_count"], 1)
                profiles = client.list_profiles("voltage sensitivity")
                self.assertEqual(len(profiles), 1)
                self.assertEqual(len(profiles[0].protocol), 1)
                self.assertAlmostEqual(
                    profiles[0].protocol[0].current_ampere,
                    -1.0,
                )
                self.assertEqual(profiles[0].source, "battfeed-bdf")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_master_bdat_stage_uses_shared_step_analysis(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data_directory = root / "data"
            data_directory.mkdir()
            bdf_path = self._write_bdf(data_directory)
            context = SimpleNamespace(
                artefacts={"bdf": bdf_path},
                config={"identity": self._identity()},
                paths=SimpleNamespace(root=root, data=data_directory),
                run_id="shared-bdf-test",
            )

            artefacts, details = analyse_with_bdat(context)

            self.assertEqual(details["row_count"], 5)
            self.assertEqual(details["step_count"], 1)
            self.assertEqual(
                artefacts,
                [data_directory / "bdat_step_summary.json"],
            )
            self.assertEqual(
                context.artefacts["bdat_summary"],
                data_directory / "bdat_step_summary.json",
            )


if __name__ == "__main__":
    unittest.main()
