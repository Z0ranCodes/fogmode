from collections.abc import Iterable, Mapping


def find_next_service(
    scheduled_arrival_ts: int,
    mean_delay_min: float,
    walk_mean_min: float,
    walk_sd_min: float,
    services: Iterable[Mapping[str, object]],
) -> dict[str, object] | None:
    """Select the earliest later service after a conservative predicted ready time.

    Timestamps are UTC epoch seconds. The one-standard-deviation walk margin is
    included in the ready time; service rows are expected to be destination-filtered.
    """
    ready_ts = scheduled_arrival_ts + int(
        (mean_delay_min + walk_mean_min + walk_sd_min) * 60
    )
    candidates = [
        service
        for service in services
        if int(service["departure_ts"]) > ready_ts
    ]
    if not candidates:
        return None

    selected = min(candidates, key=lambda service: int(service["departure_ts"]))
    return {
        "train_id": selected["train_id"],
        "train_name": selected.get("train_name", selected["train_id"]),
        "departure_ts": int(selected["departure_ts"]),
        "platform": selected.get("platform"),
    }
