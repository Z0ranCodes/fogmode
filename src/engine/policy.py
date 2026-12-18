from dataclasses import dataclass


LEVELS = ("NONE", "WATCH", "WARNING", "ACT")
BASE_THRESHOLDS = {"WATCH": 0.25, "WARNING": 0.50, "ACT": 0.75}


@dataclass(frozen=True)
class PolicyDecision:
    level: str
    below_count: int
    alert: bool


def gap_multiplier(gap_min: float) -> float:
    """Return the risk multiplier for the wait until the next alternative."""
    if gap_min >= 120:
        return 0.6
    if gap_min >= 60:
        return 0.8
    if gap_min >= 20:
        return 1.0
    return 1.2


def thresholds(gap_min: float) -> dict[str, float]:
    multiplier = gap_multiplier(gap_min)
    return {
        level: min(0.95, threshold * multiplier)
        for level, threshold in BASE_THRESHOLDS.items()
    }


def level_for_probability(probability: float, gap_min: float) -> str:
    configured = thresholds(gap_min)
    for level in reversed(LEVELS[1:]):
        if probability >= configured[level]:
            return level
    return "NONE"


def evaluate_policy(
    probability: float,
    current_level: str = "NONE",
    below_count: int = 0,
    gap_min: float = 60,
) -> PolicyDecision:
    """Apply immediate escalation and two-reading de-escalation hysteresis."""
    if current_level not in LEVELS:
        raise ValueError(f"Unknown alert level: {current_level}")
    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be between 0 and 1")
    if below_count < 0:
        raise ValueError("below_count cannot be negative")

    desired_level = level_for_probability(probability, gap_min)
    current_index = LEVELS.index(current_level)
    desired_index = LEVELS.index(desired_level)

    if desired_index > current_index:
        return PolicyDecision(desired_level, 0, True)
    if desired_index == current_index:
        return PolicyDecision(current_level, 0, False)

    clear_threshold = thresholds(gap_min)[current_level] - 0.10
    if probability < clear_threshold:
        next_below_count = below_count + 1
        if next_below_count >= 2:
            return PolicyDecision(desired_level, 0, False)
        return PolicyDecision(current_level, next_below_count, False)
    return PolicyDecision(current_level, 0, False)
