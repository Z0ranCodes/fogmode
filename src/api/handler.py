import base64
import json
import os
import re
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import unquote


_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    r"(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}$"
)
_SCENARIOS = {"clean", "fog_creep", "data_blackout", "recovery"}
_DYNAMODB_RESOURCE: Any = None


class RequestError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


TableProvider = Callable[[str], Any]


def _table(name: str, table_provider: TableProvider | None) -> Any:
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


def _response(status_code: int, payload: Any = None) -> dict[str, Any]:
    headers = {
        "content-type": "application/json",
        "access-control-allow-origin": "*",
    }
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": "" if payload is None else json.dumps(_jsonable(payload)),
    }


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, Mapping):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    return value


def _body(event: Mapping[str, Any]) -> dict[str, Any]:
    raw_body = event.get("body")
    if not isinstance(raw_body, str):
        raise RequestError("invalid_body")
    try:
        if event.get("isBase64Encoded"):
            raw_body = base64.b64decode(raw_body, validate=True).decode("utf-8")
        payload = json.loads(raw_body)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise RequestError("invalid_json") from None
    if not isinstance(payload, dict):
        raise RequestError("invalid_body")
    return payload


def _required_object(payload: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise RequestError("invalid_body")
    return value


def _required_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RequestError("invalid_field")
    return value.strip()


def _decimal_number(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise RequestError("invalid_number")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise RequestError("invalid_number") from None
    if not number.is_finite():
        raise RequestError("invalid_number")
    return number


def _epoch_seconds(value: Any) -> Decimal:
    number = _decimal_number(value)
    if number != number.to_integral_value():
        raise RequestError("invalid_time")
    return number


def _validated_leg(payload: Mapping[str, Any], key: str, time_fields: tuple[str, ...]) -> dict[str, Any]:
    leg = _required_object(payload, key)
    required_fields = {
        "train_id",
        "from",
        "to",
        *time_fields,
    }
    if key == "leg2":
        required_fields.add("dest")
    if any(field not in leg for field in required_fields):
        raise RequestError("missing_field")
    if set(leg) - required_fields:
        raise RequestError("unexpected_field")

    result = {field: leg[field] for field in required_fields}
    for field in ("train_id", "from", "to"):
        result[field] = _required_text(leg[field])
    if key == "leg2":
        result["dest"] = _required_text(leg["dest"])
    for field in time_fields:
        result[field] = _epoch_seconds(leg[field])
    return result


def _validated_trip(payload: Mapping[str, Any], now: int) -> dict[str, Any]:
    allowed_fields = {"leg1", "leg2", "walk_mean", "walk_sd", "email"}
    if any(field not in payload for field in allowed_fields):
        raise RequestError("missing_field")
    if set(payload) - allowed_fields:
        raise RequestError("unexpected_field")

    leg1 = _validated_leg(payload, "leg1", ("sched_dep", "sched_arr_transfer"))
    leg2 = _validated_leg(payload, "leg2", ("sched_dep",))
    if leg2["sched_dep"] <= leg1["sched_arr_transfer"]:
        raise RequestError("invalid_connection_times")
    if leg2["sched_dep"] <= Decimal(now):
        raise RequestError("departure_not_future")

    walk_mean = _decimal_number(payload["walk_mean"])
    walk_sd = _decimal_number(payload["walk_sd"])
    if not Decimal(1) <= walk_mean <= Decimal(30):
        raise RequestError("walk_mean_out_of_range")
    if not Decimal(0) <= walk_sd <= Decimal(10):
        raise RequestError("walk_sd_out_of_range")

    email = _required_text(payload["email"])
    local_part = email.partition("@")[0]
    if len(email) > 254 or len(local_part) > 64 or not _EMAIL_RE.fullmatch(email):
        raise RequestError("invalid_email")

    try:
        service_date = datetime.fromtimestamp(
            int(leg1["sched_dep"]), timezone.utc
        ).date().isoformat()
    except (OverflowError, OSError, ValueError):
        raise RequestError("invalid_time") from None
    return {
        "leg1": leg1,
        "leg2": leg2,
        "leg1_train_key": f"{leg1['train_id']}#{service_date}",
        "walk_mean": walk_mean,
        "walk_sd": walk_sd,
        "email": email,
    }


def _create_trip(
    payload: Mapping[str, Any],
    now: int,
    table_provider: TableProvider | None,
) -> dict[str, Any]:
    trip = _validated_trip(payload, now)
    trip_id = str(uuid.uuid4())
    item = {
        **trip,
        "trip_id": trip_id,
        "status": "ACTIVE",
        "alert_state": "NONE",
        "below_count": Decimal(str(0)),
        "next_eval_ts": Decimal(str(now)),
        "ttl": trip["leg2"]["sched_dep"] + Decimal(86400),
    }
    _table("TRIPS_TABLE", table_provider).put_item(Item=item)
    return _response(201, {"trip_id": trip_id})


def _query_latest_observation(
    table_provider: TableProvider | None,
    train_key: str,
) -> dict[str, Any] | None:
    response = _table("OBS_TABLE", table_provider).query(
        KeyConditionExpression="#partition_key = :partition_key",
        ExpressionAttributeNames={"#partition_key": "train_key"},
        ExpressionAttributeValues={":partition_key": train_key},
        ScanIndexForward=False,
        Limit=1,
    )
    observations = response.get("Items", [])
    return observations[0] if observations else None


def _get_trip(
    trip_id: str,
    now: int,
    table_provider: TableProvider | None,
) -> dict[str, Any]:
    response = _table("TRIPS_TABLE", table_provider).get_item(
        Key={"trip_id": trip_id}
    )
    trip = response.get("Item")
    if trip is None:
        return _response(404, {"error": "trip_not_found"})

    latest = None
    train_key = trip.get("leg1_train_key")
    if train_key is None:
        leg1 = trip.get("leg1", {})
        if leg1.get("train_id") and leg1.get("sched_dep") is not None:
            service_date = datetime.fromtimestamp(
                int(leg1["sched_dep"]), timezone.utc
            ).date().isoformat()
            train_key = f"{leg1['train_id']}#{service_date}"
    if train_key is not None:
        latest = _query_latest_observation(table_provider, train_key)

    data_age_min = None
    stale = True
    if latest is not None:
        age_reference_ts = now
        if trip.get("status") == "ENDED":
            age_reference_ts = int(trip.get("last_eval_ts", now))
        age_seconds = max(0, age_reference_ts - int(latest["reported_at"]))
        data_age_min = age_seconds / 60
        stale = data_age_min > 20

    alerts_response = _table("ALERTS_TABLE", table_provider).query(
        KeyConditionExpression="#partition_key = :partition_key",
        ExpressionAttributeNames={"#partition_key": "trip_id"},
        ExpressionAttributeValues={":partition_key": trip_id},
        ScanIndexForward=False,
        Limit=10,
    )
    return _response(
        200,
        {
            "trip": trip,
            "last_p": trip.get("last_p"),
            "alert_state": trip.get("alert_state"),
            "data_age_min": data_age_min,
            "stale": stale,
            "alerts": alerts_response.get("Items", []),
        },
    )


def _end_trip(trip_id: str, table_provider: TableProvider | None) -> dict[str, Any]:
    table = _table("TRIPS_TABLE", table_provider)
    if not table.get_item(Key={"trip_id": trip_id}).get("Item"):
        return _response(404, {"error": "trip_not_found"})
    result = table.update_item(
        Key={"trip_id": trip_id},
        UpdateExpression="SET #status = :status",
        ConditionExpression="attribute_exists(trip_id)",
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={":status": "ENDED"},
        ReturnValues="ALL_NEW",
    )
    if not result.get("Attributes"):
        return _response(404, {"error": "trip_not_found"})
    return _response(204)


def _start_scenario(
    trip_id: str,
    payload: Mapping[str, Any],
    now: int,
    table_provider: TableProvider | None,
) -> dict[str, Any]:
    scenario = payload.get("scenario")
    if not isinstance(scenario, str) or scenario not in _SCENARIOS:
        raise RequestError("invalid_scenario")
    table = _table("TRIPS_TABLE", table_provider)
    if not table.get_item(Key={"trip_id": trip_id}).get("Item"):
        return _response(404, {"error": "trip_not_found"})
    result = table.update_item(
        Key={"trip_id": trip_id},
        UpdateExpression="SET #scenario = :scenario, #sim_start = :sim_start",
        ConditionExpression="attribute_exists(trip_id)",
        ExpressionAttributeNames={
            "#scenario": "sim_scenario",
            "#sim_start": "sim_start",
        },
        ExpressionAttributeValues={
            ":scenario": scenario,
            ":sim_start": Decimal(str(now)),
        },
        ReturnValues="ALL_NEW",
    )
    if not result.get("Attributes"):
        return _response(404, {"error": "trip_not_found"})
    return _response(200, {"trip_id": trip_id, "scenario": scenario})


def _route(event: Mapping[str, Any]) -> tuple[str, str, str | None]:
    request_context = event.get("requestContext", {})
    http = request_context.get("http", {}) if isinstance(request_context, Mapping) else {}
    method = http.get("method") or event.get("httpMethod") or ""
    route_key = (
        request_context.get("routeKey")
        if isinstance(request_context, Mapping)
        else None
    )
    path = event.get("rawPath") or event.get("path") or http.get("path") or ""
    if not path and isinstance(route_key, str) and " " in route_key:
        path = route_key.split(" ", 1)[1]
    path_parameters = event.get("pathParameters") or {}
    trip_id = path_parameters.get("id") if isinstance(path_parameters, Mapping) else None

    if method == "GET" and path == "/health":
        return method, path, None
    if method == "POST" and path == "/trips":
        return method, path, None
    if method in {"GET", "DELETE"}:
        match = re.fullmatch(r"/trips/([^/]+)", path)
        if match:
            return method, "/trips/{id}", str(trip_id or unquote(match.group(1)))
    if method == "POST":
        match = re.fullmatch(r"/sim/([^/]+)/start", path)
        if match:
            return method, "/sim/{id}/start", str(trip_id or unquote(match.group(1)))
    return method, path, None


def lambda_handler(
    event: dict[str, Any],
    context: object,
    *,
    table_provider: TableProvider | None = None,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    del context
    method, path, trip_id = _route(event)
    now = int(now_fn())

    try:
        if method == "GET" and path == "/health":
            return _response(200, {"ok": True})
        if method == "POST" and path == "/trips":
            return _create_trip(_body(event), now, table_provider)
        if trip_id is not None and method == "GET" and path == "/trips/{id}":
            return _get_trip(trip_id, now, table_provider)
        if trip_id is not None and method == "DELETE" and path == "/trips/{id}":
            return _end_trip(trip_id, table_provider)
        if trip_id is not None and method == "POST" and path == "/sim/{id}/start":
            return _start_scenario(trip_id, _body(event), now, table_provider)
    except RequestError as error:
        return _response(400, {"error": error.code})
    return _response(404, {"error": "not_found"})
