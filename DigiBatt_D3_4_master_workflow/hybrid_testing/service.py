"""Local reference stub for the proposed battfeed profile API."""

from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .profile import TestProfile
from .profile_store import JsonProfileStore


class LocalBattfeedApiStubHandler(BaseHTTPRequestHandler):
    """Development-only implementation of the provisional HTTP contract."""

    server_version = "DigiBattLocalBattfeedApiStub/0.1"

    @property
    def store(self) -> JsonProfileStore:
        return self.server.profile_store  # type: ignore[attr-defined]

    def _write_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object")
        return payload

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/health":
                self._write_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "service": "local-battfeed-api-stub",
                        "api_version": "0.1",
                        "profile_count": self.store.count(),
                    },
                )
                return
            if parsed.path == "/profiles":
                requirement = parse_qs(parsed.query).get("requirement", [""])[0]
                profiles = self.store.list_profiles(requirement)
                self._write_json(
                    HTTPStatus.OK,
                    {
                        "profiles": [profile.to_payload() for profile in profiles],
                        "count": len(profiles),
                    },
                )
                return
            self._write_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self._write_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/profiles":
            self._write_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})
            return
        try:
            profile = TestProfile.from_payload(self._read_json())
            stored = self.store.store_profile(profile)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            self._write_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        self._write_json(HTTPStatus.CREATED, {"profile": stored.to_payload()})

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


def create_stub_server(
    host: str,
    port: int,
    store_path: str | Path,
) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), LocalBattfeedApiStubHandler)
    server.profile_store = JsonProfileStore(store_path)  # type: ignore[attr-defined]
    return server


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the local reference stub for the proposed battfeed profile API"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--store", type=Path, default=Path("outputs/battfeed_profiles.json"))
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    server = create_stub_server(arguments.host, arguments.port, arguments.store)
    host, port = server.server_address
    print(f"local battfeed API stub listening on http://{host}:{port}")
    print("provisional profile API version: 0.1")
    print(f"profile store: {arguments.store.resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
