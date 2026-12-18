from datetime import datetime, timezone

from engine.nextservice import find_next_service


def test_next_service_selection_crosses_midnight():
    arrival = int(datetime(2026, 12, 18, 23, 45, tzinfo=timezone.utc).timestamp())
    midnight = int(datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc).timestamp())
    after_midnight = midnight + 60
    services = [
        {
            "train_id": "EARLY",
            "departure_ts": midnight - 120,
            "platform": "1",
        },
        {
            "train_id": "READY",
            "departure_ts": midnight,
            "platform": "2",
        },
        {
            "train_id": "LATER",
            "departure_ts": after_midnight,
            "platform": "3",
        },
        {
            "train_id": "LAST",
            "departure_ts": int((datetime(2026, 12, 19, 0, 10, tzinfo=timezone.utc)).timestamp()),
            "platform": "4",
        },
    ]

    result = find_next_service(arrival, 5, 7, 3, services)

    assert result is not None
    assert result["train_id"] == "LATER"
    assert result["departure_ts"] == after_midnight
