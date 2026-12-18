from math import erf, sqrt


def phi(value: float) -> float:
    """Return the standard normal cumulative distribution function."""
    return 0.5 * (1.0 + erf(value / sqrt(2.0)))


def delay_sigma(age_min: float, s0: float = 2.0, k: float = 1.5) -> float:
    """Estimate delay uncertainty, widening as the report gets older."""
    return s0 + k * sqrt(max(age_min, 0.0))


def p_miss(
    sched_arr1: float,
    dep2: float,
    mu_delay: float,
    age_min: float,
    walk_mean: float,
    walk_sd: float,
    s0: float = 2.0,
    k: float = 1.5,
) -> float:
    """Estimate the probability of missing leg 2; all inputs are in minutes."""
    sigma = delay_sigma(age_min, s0, k)
    slack_mean = (dep2 - sched_arr1) - mu_delay - walk_mean
    sd = sqrt(sigma**2 + walk_sd**2)
    return phi(-slack_mean / sd)


def is_stale(age_min: float) -> bool:
    """Reports older than 20 minutes are stale."""
    return age_min > 20.0
