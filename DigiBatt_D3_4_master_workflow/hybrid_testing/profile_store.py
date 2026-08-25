"""Persistent JSON storage for battfeed test profiles."""

from __future__ import annotations

import json
from pathlib import Path

from .profile import TestProfile


class JsonProfileStore:
    """Keep a small collection of test profiles in one local JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _load(self) -> list[TestProfile]:
        if not self.path.exists():
            return []
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise ValueError(f"Profile store must contain a JSON list: {self.path}")
        return [TestProfile.from_payload(item) for item in payload]

    def list_profiles(self, requirement: str = "") -> list[TestProfile]:
        profiles = self._load()
        query = requirement.strip().casefold()
        if not query:
            return profiles
        return [
            profile
            for profile in profiles
            if query in profile.requirement.casefold()
        ]

    def store_profile(self, profile: TestProfile) -> TestProfile:
        profiles = self._load()
        by_id = {item.profile_id: item for item in profiles}
        by_id[profile.profile_id] = profile
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                [item.to_payload() for item in by_id.values()],
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return profile

    def count(self) -> int:
        return len(self._load())
