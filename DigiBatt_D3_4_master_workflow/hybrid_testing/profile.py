"""Small shared contract for historical and generated test profiles."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import isfinite
from typing import Any, Mapping


@dataclass(frozen=True)
class TestStep:
    """One protocol step using the established test-request field names."""

    sequence: int
    step_type: str
    current_ampere: float
    duration_second: float
    current_sign_convention: str = "positive_charge_negative_discharge"

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("sequence must be at least 1")
        if self.step_type != "constant_current":
            raise ValueError("only constant_current protocol steps are supported")
        if not isfinite(self.current_ampere):
            raise ValueError("current_ampere must be finite")
        if not isfinite(self.duration_second) or self.duration_second <= 0:
            raise ValueError("duration_second must be finite and positive")
        if self.current_sign_convention != "positive_charge_negative_discharge":
            raise ValueError("unsupported current_sign_convention")

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "TestStep":
        return cls(
            sequence=int(payload.get("sequence", 0)),
            step_type=str(payload.get("step_type", "")),
            current_ampere=float(payload.get("current_ampere", "nan")),
            duration_second=float(payload.get("duration_second", "nan")),
            current_sign_convention=str(payload.get("current_sign_convention", "")),
        )


@dataclass(frozen=True)
class TestProfile:
    """A test profile exchanged through the provisional battfeed profile API.

    ``protocol`` uses the same step fields and current convention as
    ``schemas/test_request.schema.json``.
    """

    profile_id: str
    requirement: str
    protocol: list[TestStep]
    objective_value: float | None
    objective_direction: str = "minimize"
    source: str = "hybrid_testing_pipeline"
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.profile_id.strip():
            raise ValueError("profile_id must not be empty")
        if not self.requirement.strip():
            raise ValueError("requirement must not be empty")
        if not self.protocol:
            raise ValueError("a profile must contain at least one step")
        if [step.sequence for step in self.protocol] != list(
            range(1, len(self.protocol) + 1)
        ):
            raise ValueError("protocol step sequences must be consecutive from 1")
        if self.objective_value is not None and not isfinite(self.objective_value):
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
        objective_value = payload.get("objective_value")
        return cls(
            profile_id=str(payload.get("profile_id", "")),
            requirement=str(payload.get("requirement", "")),
            protocol=[
                TestStep.from_payload(step)
                for step in payload.get("protocol", [])
            ],
            objective_value=(
                None if objective_value is None else float(objective_value)
            ),
            objective_direction=str(payload.get("objective_direction", "minimize")),
            source=str(payload.get("source", "hybrid_testing_pipeline")),
            metadata=dict(metadata),
        )
