"""Selection of historical or newly generated test profiles."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Sequence

from .profile import TestProfile


@dataclass(frozen=True)
class SelectionResult:
    """Evaluated candidates and the profile selected from them."""

    selected_source: str
    selected_profile: TestProfile
    historical_profiles: list[TestProfile]
    generated_profile: TestProfile

    def to_payload(self) -> dict[str, object]:
        return {
            "decision": {
                "selected_source": self.selected_source,
                "winning_objective": self.selected_profile.objective_value,
                "selected_profile": self.selected_profile.to_payload(),
            },
            "candidates": {
                "historical": [
                    profile.to_payload() for profile in self.historical_profiles
                ],
                "generated": self.generated_profile.to_payload(),
            },
        }


def evaluate_and_select_profile(
    historical_profiles: Sequence[TestProfile],
    generated_profile: TestProfile,
    evaluate: Callable[[TestProfile], float],
) -> SelectionResult:
    """Score historical profiles and select the best comparable candidate.

    The generated profile is already scored by the master DoE stage. Historical
    profiles are deliberately re-evaluated with the same current-run objective.
    As in the original Hybrid Testing Pipeline, historical data wins a tie.
    """

    if generated_profile.objective_value is None:
        raise ValueError("generated profile must have an objective value")

    direction = generated_profile.objective_direction
    evaluated_historical = [
        replace(
            profile,
            objective_value=float(evaluate(profile)),
            objective_direction=direction,
        )
        for profile in historical_profiles
    ]

    if direction == "maximize":
        best_historical = max(
            evaluated_historical,
            key=lambda profile: float(profile.objective_value),
            default=None,
        )
        historical_wins = (
            best_historical is not None
            and float(best_historical.objective_value)
            >= float(generated_profile.objective_value)
        )
    else:
        best_historical = min(
            evaluated_historical,
            key=lambda profile: float(profile.objective_value),
            default=None,
        )
        historical_wins = (
            best_historical is not None
            and float(best_historical.objective_value)
            <= float(generated_profile.objective_value)
        )

    selected = best_historical if historical_wins else generated_profile
    return SelectionResult(
        selected_source="historical" if historical_wins else "generated",
        selected_profile=selected,
        historical_profiles=evaluated_historical,
        generated_profile=generated_profile,
    )
