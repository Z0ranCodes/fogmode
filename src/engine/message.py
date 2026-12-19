from collections.abc import Mapping
from datetime import datetime, timedelta, timezone


IST = timezone(timedelta(hours=5, minutes=30))


def build_message(
    station: str,
    probability: float,
    next_service: Mapping[str, object] | None,
    stale: bool = False,
) -> str:
    """Build a factual alert without implying the connection outcome is certain."""
    percentage = round(probability * 100)
    if next_service is None:
        next_option = "No later service found."
    else:
        train = next_service.get("train_name") or next_service["train_id"]
        departure_ts = next_service.get("departure_ts")
        if departure_ts is not None:
            departure_time = datetime.fromtimestamp(
                int(departure_ts), IST
            ).strftime("%Y-%m-%d %H:%M IST")
        else:
            departure_time = str(next_service["time"])
            if not departure_time.endswith(" IST"):
                departure_time += " IST"
        next_option = f"Next option: {train} at {departure_time}."

    message = (
        f"Your connection at {station} is about {percentage} percent likely "
        f"to be missed. {next_option}"
    )
    if stale:
        message += " Low confidence: the latest train report is stale."
    return message
