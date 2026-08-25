"""Small shared contract for historical and generated test profiles."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import isfinite
from typing import Any, Mapping


@dataclass(frozen=True)
class TestProfile:
    """A test profile exchanged through the provisional battfeed profile API.

    Parallel duration and current lists support both the current one-step D3.4
    candidate and the multi-step profiles from the hybrid prototype.
    """

    profile_id: str
    requirement: str
    durations_second: list[float]
    currents_ampere: list[float]
    objective_value: float
    objective_direction: str = "minimize"
    source: str = "hybrid_testing_pipeline"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.profile_id.strip():
            raise ValueError("profile_id must not be empty")
        if not self.requirement.strip():
            raise ValueError("requirement must not be empty")
        if not self.durations_second:
            raise ValueError("a profile must contain at least one step")
        if len(self.durations_second) != len(self.currents_ampere):
            raise ValueError("durations_second and currents_ampere must have equal lengths")
        if any(not isfinite(value) or value <= 0 for value in self.durations_second):
            raise ValueError("all durations_second values must be finite and positive")
        if any(not isfinite(value) for value in self.currents_ampere):
            raise ValueError("all currents_ampere values must be finite")
        if not isfinite(self.objective_value):
            raise ValueError("objective_value must be finite")
        if self.objective_direction not in {"minimize", "maximize"}:
            raise ValueError("objective_direction must be 'minimize' or 'maximize'")

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "TestProfile":
        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a JSON object")
        return cls(
            profile_id=str(payload.get("profile_id", "")),
            requirement=str(payload.get("requirement", "")),
            durations_second=[float(value) for value in payload.get("durations_second", [])],
            currents_ampere=[float(value) for value in payload.get("currents_ampere", [])],
            objective_value=float(payload.get("objective_value", "nan")),
            objective_direction=str(payload.get("objective_direction", "minimize")),
            source=str(payload.get("source", "hybrid_testing_pipeline")),
            metadata=dict(metadata),
        )
