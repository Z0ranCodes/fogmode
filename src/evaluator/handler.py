import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from engine.message import build_message
from engine.nextservice import find_next_service
from engine.policy import evaluate_policy
from engine.risk import is_stale, p_miss


_DYNAMODB_RESOURCE: Any = None
_SNS_CLIENT: Any = None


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


def _sns_client(client: Any = None) -> Any:
    if client is not None:
        return client
    global _SNS_CLIENT
    if _SNS_CLIENT is None:
        import boto3

        _SNS_CLIENT = boto3.client("sns")
    return _SNS_CLIENT


def _due_trips(table: Any, now: int) -> list[dict[str, Any]]:
    trips = []
    query_args: dict[str, Any] = {
        "IndexName": "status-index",
        "KeyConditionExpression": Key("status").eq("ACTIVE")
        & Key("next_eval_ts").lte(Decimal(str(now))),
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


def _latest_observation(table: Any, train_key: str) -> dict[str, Any] | None:
    response = table.query(
        KeyConditionExpression=Key("train_key").eq(train_key),
        ScanIndexForward=False,
        Limit=1,
    )
    observations = response.get("Items", [])
    return observations[0] if observations else None


def _timetable_services(
    table: Any,
    station_code: str,
    cache: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    if station_code in cache:
        return cache[station_code]

    services = []
    query_args: dict[str, Any] = {
        "KeyConditionExpression": Key("station_code").eq(station_code)
    }
    while True:
        response = table.query(**query_args)
        services.extend(response.get("Items", []))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            cache[station_code] = services
            return services
        query_args["ExclusiveStartKey"] = last_key


def _update_evaluation(
    table: Any,
    trip_id: str,
    probability: float,
    now: int,
    below_count: int,
    *,
    ended: bool = False,
    alert_state: str | None = None,
) -> None:
    expression = (
        "SET #last_p = :p, #last_eval_ts = :now, "
        "#below_count = :below_count, #next_eval_ts = :next_eval"
    )
    names = {
        "#last_p": "last_p",
        "#last_eval_ts": "last_eval_ts",
        "#below_count": "below_count",
        "#next_eval_ts": "next_eval_ts",
    }
    values = {
        ":p": Decimal(str(probability)),
        ":now": Decimal(str(now)),
        ":below_count": Decimal(str(below_count)),
        ":next_eval": Decimal(str(now + 60)),
    }
    if ended:
        expression += ", #status = :ended"
        names["#status"] = "status"
        values[":ended"] = "ENDED"
    if alert_state is not None:
        expression += ", #alert_state = :alert_state"
        names["#alert_state"] = "alert_state"
        values[":alert_state"] = alert_state
    table.update_item(
        Key={"trip_id": trip_id},
        UpdateExpression=expression,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def _conditional_alert_update(
    table: Any,
    trip_id: str,
    current: str,
    decision_level: str,
    probability: float,
    now: int,
    below_count: int,
) -> None:
    table.update_item(
        Key={"trip_id": trip_id},
        UpdateExpression=(
            "SET #alert_state = :new, #last_p = :p, #last_eval_ts = :now, "
            "#below_count = :below_count, #next_eval_ts = :next_eval"
        ),
        ConditionExpression="alert_state = :old",
        ExpressionAttributeNames={
            "#alert_state": "alert_state",
            "#last_p": "last_p",
            "#last_eval_ts": "last_eval_ts",
            "#below_count": "below_count",
            "#next_eval_ts": "next_eval_ts",
        },
        ExpressionAttributeValues={
            ":old": current,
            ":new": decision_level,
            ":p": Decimal(str(probability)),
            ":now": Decimal(str(now)),
            ":below_count": Decimal(str(below_count)),
            ":next_eval": Decimal(str(now + 60)),
        },
    )


def lambda_handler(
    event: dict[str, Any],
    context: object,
    *,
    table_provider: Any = None,
    sns_client: Any = None,
    now_fn: Any = time.time,
) -> dict[str, int]:
    del event, context
    now = int(now_fn())
    trips_table = _table("TRIPS_TABLE", table_provider)
    observations_table = _table("OBS_TABLE", table_provider)
    timetable_table = _table("TIMETABLE_TABLE", table_provider)
    alerts_table = _table("ALERTS_TABLE", table_provider)
    sns = sns_client
    timetable_cache: dict[str, list[dict[str, Any]]] = {}
    evaluated = 0
    alerts_sent = 0

    for trip in _due_trips(trips_table, now):
        trip_id = str(trip["trip_id"])
        leg1 = trip["leg1"]
        leg2 = trip["leg2"]
        departure1 = int(leg1["sched_arr_transfer"])
        departure2 = int(leg2["sched_dep"])
        observation = _latest_observation(
            observations_table, _train_key(trip)
        )
        if observation is None:
            mu_delay = 0.0
            sim_start = trip.get("sim_start")
            age_min = (
                max(0.0, (now - int(sim_start)) / 60.0)
                if sim_start is not None
                else 0.0
            )
        else:
            mu_delay = float(observation.get("delay_min", 0))
            age_min = max(
                0.0, (now - int(observation["reported_at"])) / 60.0
            )
        stale = is_stale(age_min)

        services = _timetable_services(
            timetable_table, str(leg1["to"]), timetable_cache
        )
        destination = str(leg2.get("dest", leg2["to"]))
        alternatives = []
        for service in services:
            service_destination = service.get(
                "dest", service.get("destination")
            )
            if service_destination is not None and str(service_destination) != destination:
                continue
            if int(service["departure_ts"]) <= departure2:
                continue
            alternatives.append(service)
        next_service = find_next_service(
            departure1,
            mu_delay,
            float(trip["walk_mean"]),
            float(trip["walk_sd"]),
            alternatives,
        )
        gap_min = (
            max(0.0, (int(next_service["departure_ts"]) - departure2) / 60.0)
            if next_service is not None
            else 60.0
        )

        probability = p_miss(
            departure1 / 60.0,
            departure2 / 60.0,
            mu_delay,
            age_min,
            float(trip["walk_mean"]),
            float(trip["walk_sd"]),
        )
        current = str(trip.get("alert_state", "NONE"))
        below_count = int(trip.get("below_count", 0))
        decision = evaluate_policy(
            probability, current, below_count, gap_min
        )
        evaluated += 1
        print(
            json.dumps(
                {
                    "trip": trip_id,
                    "p": probability,
                    "level": decision.level,
                    "age_min": age_min,
                    "stale": stale,
                },
                separators=(",", ":"),
            )
        )

        if departure2 <= now:
            _update_evaluation(
                trips_table,
                trip_id,
                probability,
                now,
                decision.below_count,
                ended=True,
            )
            continue

        if not decision.alert:
            _update_evaluation(
                trips_table,
                trip_id,
                probability,
                now,
                decision.below_count,
                alert_state=decision.level,
            )
            continue

        try:
            _conditional_alert_update(
                trips_table,
                trip_id,
                current,
                decision.level,
                probability,
                now,
                decision.below_count,
            )
        except ClientError as error:
            if (
                error.response.get("Error", {}).get("Code")
                != "ConditionalCheckFailedException"
            ):
                raise
            _update_evaluation(
                trips_table,
                trip_id,
                probability,
                now,
                decision.below_count,
            )
            continue

        message = build_message(
            str(leg1["to"]), probability, next_service, stale
        )
        alerts_table.put_item(
            Item={
                "trip_id": trip_id,
                "ts": Decimal(str(now)),
                "level": decision.level,
                "p_miss": Decimal(str(probability)),
                "message": message,
                "next_service": (
                    {
                        "train_id": str(next_service["train_id"]),
                        "train_name": str(
                            next_service.get("train_name")
                            or next_service["train_id"]
                        ),
                        "dep_ts": Decimal(
                            str(int(next_service["departure_ts"]))
                        ),
                    }
                    if next_service is not None
                    else None
                ),
                "ttl": Decimal(str(now + 7 * 86400)),
            }
        )
        if sns is None:
            sns = _sns_client()
        topic_arn = os.environ.get("TOPIC_ARN")
        if not topic_arn:
            raise RuntimeError("Missing required environment variable: TOPIC_ARN")
        sns.publish(
            TopicArn=topic_arn,
            Message=message,
            Subject=f"Fog Mode: {decision.level} - connection at risk",
            MessageAttributes={
                "trip_id": {
                    "DataType": "String",
                    "StringValue": trip_id,
                }
            },
        )
        alerts_sent += 1

    return {"evaluations": evaluated, "alerts_sent": alerts_sent}
