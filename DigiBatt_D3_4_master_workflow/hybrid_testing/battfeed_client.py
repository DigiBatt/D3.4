"""HTTP client for the provisional battfeed test-profile API boundary."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .profile import TestProfile

PROFILE_API_VERSION = "0.1"


class BattfeedHttpClient:
    """Use the minimal battfeed profile-service API required by D3.4."""

    def __init__(self, base_url: str, timeout_second: float = 10.0) -> None:
        if not base_url.strip():
            raise ValueError("base_url must not be empty")
        if timeout_second <= 0:
            raise ValueError("timeout_second must be positive")
        self.base_url = base_url.rstrip("/")
        self.timeout_second = float(timeout_second)

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_second) as response:
                text = response.read().decode("utf-8")
                return json.loads(text) if text else {}
        except HTTPError as error:
            response_body = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"battfeed service returned HTTP {error.code}: {response_body}"
            ) from error
        except URLError as error:
            raise ConnectionError(
                f"Could not reach battfeed service at {self.base_url}: {error.reason}"
            ) from error

    def health(self) -> dict[str, Any]:
        response = self._request_json("GET", "/health")
        if not isinstance(response, dict) or response.get("status") != "ok":
            raise RuntimeError("battfeed service returned an invalid health response")
        if response.get("api_version") != PROFILE_API_VERSION:
            raise RuntimeError(
                "battfeed profile API version mismatch: "
                f"expected {PROFILE_API_VERSION}, got {response.get('api_version')!r}"
            )
        return response

    def list_profiles(self, requirement: str) -> list[TestProfile]:
        response = self._request_json(
            "GET", "/profiles", query={"requirement": requirement}
        )
        if not isinstance(response, dict) or not isinstance(response.get("profiles"), list):
            raise RuntimeError("battfeed service returned an invalid profiles response")
        return [TestProfile.from_payload(item) for item in response["profiles"]]

    def store_profile(self, profile: TestProfile) -> TestProfile:
        response = self._request_json("POST", "/profiles", payload=profile.to_payload())
        if not isinstance(response, dict) or not isinstance(response.get("profile"), dict):
            raise RuntimeError("battfeed service returned an invalid stored-profile response")
        return TestProfile.from_payload(response["profile"])
