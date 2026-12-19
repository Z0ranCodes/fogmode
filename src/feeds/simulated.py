import random

from feeds.base import FeedAdapter


FOG_CREEP_RATE = 0.5
_NO_REPORT_PROBABILITY = 0.4
_NOISE_SD_MIN = 0.8
_BLACKOUT_START_MIN = 15
_BLACKOUT_END_MIN = 40


class SimulatedFeed(FeedAdapter):
    def get_report(self, trip_id: str, scenario: str, minute: int) -> float | None:
        if scenario not in {"clean", "fog_creep", "data_blackout", "recovery"}:
            raise ValueError(f"Unknown simulation scenario: {scenario}")
        if minute < 0:
            raise ValueError("minute cannot be negative")

        rng = random.Random(f"{trip_id}{minute}")
        if scenario == "data_blackout" and _BLACKOUT_START_MIN <= minute <= _BLACKOUT_END_MIN:
            return None
        if rng.random() < _NO_REPORT_PROBABILITY:
            return None

        if scenario == "clean":
            true_delay = 0.0
        elif scenario in {"fog_creep", "data_blackout"}:
            true_delay = minute * FOG_CREEP_RATE
        else:
            true_delay = max(0.0, min(minute, 60 - minute) * FOG_CREEP_RATE)

        return max(0.0, true_delay + rng.gauss(0.0, _NOISE_SD_MIN))
