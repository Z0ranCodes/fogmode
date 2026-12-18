import pytest

from engine.risk import delay_sigma, is_stale, p_miss


@pytest.mark.parametrize(
    ("delay", "expected"),
    [(3, 0.196), (8, 0.5), (12, 0.754)],
)
def test_worked_examples(delay, expected):
    probability = p_miss(0, 15, delay, 4, 7, 3)
    assert probability == pytest.approx(expected, abs=0.005)


def test_stale_report_widens_uncertainty_and_increases_positive_slack_risk():
    fresh_probability = p_miss(0, 15, 3, 0, 7, 3)
    stale_probability = p_miss(0, 15, 3, 16, 7, 3)

    assert delay_sigma(16) > delay_sigma(0)
    assert stale_probability > fresh_probability
    assert not is_stale(20)
    assert is_stale(20.01)
