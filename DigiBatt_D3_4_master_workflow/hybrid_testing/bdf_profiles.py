"""Convert shared BDAT step summaries into historical test profiles."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .bdf_processing import analyse_bdf_steps
from .profile import TestProfile, TestStep


def profile_from_bdf(
    path: str | Path,
    requirement: str,
    identity: Mapping[str, Any],
) -> TestProfile:
    """Create a protocol profile using the same BDAT analysis as master.py."""

    bdf_path = Path(path)
    summary = analyse_bdf_steps(
        bdf_path,
        identity,
        cycling_name=f"Historical battfeed run {bdf_path.name}",
        source_bdf=bdf_path.name,
    )
    protocol: list[TestStep] = []
    for step in summary["steps"]:
        if step["type"] != "CCStep" or "current" not in step:
            raise ValueError(
                f"Unsupported BDAT step in {bdf_path}: {step['type']}"
            )
        protocol.append(
            TestStep(
                sequence=len(protocol) + 1,
                step_type="constant_current",
                current_ampere=float(step["current"]),
                duration_second=float(step["duration_second"]),
            )
        )

    return TestProfile(
        profile_id=bdf_path.name.removesuffix(".bdf.csv"),
        requirement=requirement,
        protocol=protocol,
        objective_value=None,
        objective_direction="maximize",
        source="battfeed-bdf",
        metadata={"bdat_summary": summary},
    )


class BdfProfileSource:
    """Read historical profiles from battfeed BDF files via shared BDAT logic."""

    def __init__(
        self,
        directory: str | Path | None,
        requirement: str,
        identity: Mapping[str, Any] | None = None,
    ) -> None:
        self.directory = None if directory is None else Path(directory)
        self.requirement = requirement
        self.identity = identity

    def list_profiles(self, requirement: str = "") -> list[TestProfile]:
        if self.directory is None or not self.directory.exists():
            return []
        if self.identity is None:
            raise ValueError("BDF profile conversion requires cell identity settings")
        query = requirement.strip().casefold()
        if query and query not in self.requirement.casefold():
            return []
        return [
            profile_from_bdf(path, self.requirement, self.identity)
            for path in sorted(self.directory.glob("*.bdf.csv"))
        ]
