from collections.abc import Mapping
from datetime import datetime, timezone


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
        departure_time = next_service.get("time")
        if departure_time is None:
            departure_time = datetime.fromtimestamp(
                int(next_service["departure_ts"]), timezone.utc
            ).strftime("%Y-%m-%d %H:%M UTC")
        next_option = f"Next option: {train} at {departure_time}."

    message = (
        f"Your connection at {station} is about {percentage} percent likely "
        f"to be missed. {next_option}"
    )
    if stale:
        message += " Low confidence: the latest train report is stale."
    return message
