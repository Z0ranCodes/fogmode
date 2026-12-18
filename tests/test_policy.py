import pytest

from engine.policy import evaluate_policy, gap_multiplier, thresholds


def test_escalation_is_immediate():
    decision = evaluate_policy(0.80)

    assert decision.level == "ACT"
    assert decision.below_count == 0
    assert decision.alert


def test_deescalation_requires_two_consecutive_readings():
    first = evaluate_policy(0.25, "WARNING", gap_min=60)
    second = evaluate_policy(0.25, "WARNING", below_count=first.below_count, gap_min=60)

    assert first.level == "WARNING"
    assert first.below_count == 1
    assert not first.alert
    assert second.level == "WATCH"
    assert second.below_count == 0
    assert not second.alert


@pytest.mark.parametrize(
    ("gap", "expected_multiplier"),
    [(120, 0.6), (119, 0.8), (60, 0.8), (59, 1.0), (20, 1.0), (19, 1.2)],
)
def test_gap_multiplier_boundaries(gap, expected_multiplier):
    assert gap_multiplier(gap) == expected_multiplier
    assert thresholds(gap)["ACT"] == min(0.95, 0.75 * expected_multiplier)
