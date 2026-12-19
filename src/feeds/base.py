from abc import ABC, abstractmethod


class FeedAdapter(ABC):
    @abstractmethod
    def get_report(self, trip_id: str, scenario: str, minute: int) -> float | None:
        """Return the simulated delay for a scenario minute, or None without a report."""
        raise NotImplementedError
