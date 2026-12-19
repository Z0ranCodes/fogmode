from engine.message import build_message


def test_message_includes_probability_next_service_and_staleness():
    message = build_message(
        "Central",
        0.196,
        {"train_id": "T42", "train_name": "Evening Express", "time": "00:15"},
        stale=True,
    )

    assert message == (
        "Your connection at Central is about 20 percent likely to be missed. "
        "Next option: Evening Express at 00:15 IST. "
        "Low confidence: the latest train report is stale."
    )


def test_message_formats_epoch_departure_as_ist():
    message = build_message(
        "Central",
        0.5,
        {"train_id": "T42", "departure_ts": 1797638460},
    )

    assert "Next option: T42 at 2026-12-19 05:31 IST." in message
