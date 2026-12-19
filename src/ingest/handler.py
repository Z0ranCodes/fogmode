import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from feeds.base import FeedAdapter
from feeds.simulated import SimulatedFeed


_DYNAMODB_RESOURCE: Any = None


def _table(name: str, table_provider: Any = None) -> Any:
    if table_provider is not None:
        return table_provider(name)

    table_name = os.environ.get(name)
    if not table_name:
        raise RuntimeError(f"Missing required environment variable: {name}")

    global _DYNAMODB_RESOURCE
    if _DYNAMODB_RESOURCE is None:
        import boto3

        _DYNAMODB_RESOURCE = boto3.resource("dynamodb")
    return _DYNAMODB_RESOURCE.Table(table_name)


def _active_trips(table: Any) -> list[dict[str, Any]]:
    trips = []
    query_args: dict[str, Any] = {
        "IndexName": "status-index",
        "KeyConditionExpression": Key("status").eq("ACTIVE"),
    }
    while True:
        response = table.query(**query_args)
        trips.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            return trips
        query_args["ExclusiveStartKey"] = last_key


def _train_key(trip: dict[str, Any]) -> str:
    key = trip.get("leg1_train_key")
    if key:
        return str(key)
    leg1 = trip["leg1"]
    service_date = datetime.fromtimestamp(
        int(leg1["sched_dep"]), timezone.utc
    ).date().isoformat()
    return f"{leg1['train_id']}#{service_date}"


def lambda_handler(
    event: dict[str, Any],
    context: object,
    *,
    table_provider: Any = None,
    feed_adapter: FeedAdapter | None = None,
    now_fn: Any = time.time,
) -> dict[str, int]:
    del event, context
    now = int(now_fn())
    trips_table = _table("TRIPS_TABLE", table_provider)
    observations_table = _table("OBS_TABLE", table_provider)
    adapter = feed_adapter or SimulatedFeed()

    active_trips = _active_trips(trips_table)
    by_train_key: dict[str, dict[str, Any]] = {}
    for trip in active_trips:
        if not trip.get("sim_scenario") or "sim_start" not in trip:
            continue
        if int(trip["leg2"]["sched_dep"]) <= now:
            continue
        train_key = _train_key(trip)
        existing = by_train_key.get(train_key)
        if existing is None or str(trip["trip_id"]) < str(existing["trip_id"]):
            by_train_key[train_key] = trip

    written = 0
    for train_key, trip in by_train_key.items():
        minute = max(0, (now - int(trip["sim_start"])) // 60)
        delay_min = adapter.get_report(
            str(trip["trip_id"]), str(trip["sim_scenario"]), minute
        )
        if delay_min is None:
            continue
        observations_table.put_item(
            Item={
                "train_key": train_key,
                "reported_at": Decimal(str(now)),
                "delay_min": Decimal(str(delay_min)),
                "source": "SIM",
                "ttl": Decimal(str(now + 7 * 86400)),
            }
        )
        written += 1

    print(
        json.dumps(
            {
                "active_trips": len(active_trips),
                "train_keys": len(by_train_key),
                "observations_written": written,
            },
            separators=(",", ":"),
        )
    )
    return {"trains_checked": len(by_train_key), "observations_written": written}
