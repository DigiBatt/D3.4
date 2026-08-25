from __future__ import annotations

import json
import sys
import threading
import unittest
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_testing import BattfeedHttpClient, TestProfile, TestStep  # noqa: E402


class ContractHandler(BaseHTTPRequestHandler):
    stored_payload: dict | None = None

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._send(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "service": "local-battfeed-api-stub",
                    "api_version": "0.1",
                },
            )
            return
        if parsed.path == "/profiles":
            requirement = parse_qs(parsed.query).get("requirement", [""])[0]
            profile = TestProfile(
                profile_id="historical-001",
                requirement=requirement,
                protocol=[TestStep(1, "constant_current", -1.0, 60.0)],
                objective_value=0.5,
                source="battfeed-history",
            )
            self._send(HTTPStatus.OK, {"profiles": [profile.to_payload()], "count": 1})
            return
        self._send(HTTPStatus.NOT_FOUND, {"error": "unknown endpoint"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/profiles":
            self._send(HTTPStatus.NOT_FOUND, {"error": "unknown endpoint"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        type(self).stored_payload = json.loads(self.rfile.read(length))
        self._send(HTTPStatus.CREATED, {"profile": type(self).stored_payload})

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        del format, args


class BattfeedHttpContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), ContractHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        host, port = cls.server.server_address
        cls.client = BattfeedHttpClient(f"http://{host}:{port}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_health_contract(self) -> None:
        self.assertEqual(
            self.client.health()["service"],
            "local-battfeed-api-stub",
        )

    def test_list_profiles_contract(self) -> None:
        profiles = self.client.list_profiles("voltage sensitivity")
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0].requirement, "voltage sensitivity")
        self.assertEqual(profiles[0].source, "battfeed-history")

    def test_store_profile_contract(self) -> None:
        profile = TestProfile(
            profile_id="candidate-001",
            requirement="voltage sensitivity",
            protocol=[
                TestStep(1, "constant_current", -1.0, 30.0),
                TestStep(2, "constant_current", 0.0, 20.0),
            ],
            objective_value=0.7,
            objective_direction="maximize",
        )
        stored = self.client.store_profile(profile)
        self.assertEqual(stored, profile)
        self.assertEqual(ContractHandler.stored_payload, profile.to_payload())

    def test_profile_rejects_nonconsecutive_steps(self) -> None:
        with self.assertRaises(ValueError):
            TestProfile(
                profile_id="invalid",
                requirement="test",
                protocol=[TestStep(2, "constant_current", 1.0, 10.0)],
                objective_value=0.0,
            )


if __name__ == "__main__":
    unittest.main()
