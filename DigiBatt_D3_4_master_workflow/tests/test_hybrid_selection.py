from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_testing import (  # noqa: E402
    TestProfile,
    TestStep,
    evaluate_and_select_profile,
)


def profile(profile_id: str, objective: float | None) -> TestProfile:
    return TestProfile(
        profile_id=profile_id,
        requirement="voltage sensitivity",
        protocol=[TestStep(1, "constant_current", -1.0, 60.0)],
        objective_value=objective,
        objective_direction="maximize",
    )


class HybridSelectionTests(unittest.TestCase):
    def test_generated_profile_wins_when_its_score_is_higher(self) -> None:
        result = evaluate_and_select_profile(
            [profile("historical", None)],
            profile("generated", 0.8),
            lambda candidate: 0.5,
        )

        self.assertEqual(result.selected_source, "generated")
        self.assertEqual(result.selected_profile.profile_id, "generated")
        self.assertEqual(result.historical_profiles[0].objective_value, 0.5)

    def test_historical_profile_wins_a_tie(self) -> None:
        result = evaluate_and_select_profile(
            [profile("historical", None)],
            profile("generated", 0.8),
            lambda candidate: 0.8,
        )

        self.assertEqual(result.selected_source, "historical")
        self.assertEqual(result.selected_profile.profile_id, "historical")

    def test_generated_profile_wins_without_history(self) -> None:
        result = evaluate_and_select_profile(
            [],
            profile("generated", 0.8),
            lambda candidate: self.fail("no historical profile should be evaluated"),
        )

        self.assertEqual(result.selected_source, "generated")


if __name__ == "__main__":
    unittest.main()
