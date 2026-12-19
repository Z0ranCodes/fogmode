import json
from copy import deepcopy
from decimal import Decimal

import pytest

from api.handler import lambda_handler


NOW = 1_800_000_000


class FakeTable:
    def __init__(self, item=None, query_items=None):
        self.item = item
        self.query_items = query_items or []
        self.put_calls = []
        self.query_calls = []
        self.update_calls = []

    def put_item(self, *, Item):
        self.put_calls.append(Item)
        self.item = Item
        return {}

    def get_item(self, *, Key):
        if self.item and self.item.get("trip_id") == Key.get("trip_id"):
            return {"Item": self.item}
        return {}

    def query(self, **kwargs):
        self.query_calls.append(kwargs)
        return {"Items": self.query_items}

    def update_item(self, **kwargs):
        self.update_calls.append(kwargs)
        if self.item is None:
            return {}
        names = kwargs["ExpressionAttributeNames"]
        values = kwargs["ExpressionAttributeValues"]
        expression = kwargs["UpdateExpression"].removeprefix("SET ").split(", ")
        for assignment in expression:
            field, value = (part.strip() for part in assignment.split("=", 1))
            self.item[names[field]] = values[value]
        return {"Attributes": self.item}


class FakeTables:
    def __init__(self, **tables):
        self.tables = tables

    def __call__(self, name):
        return self.tables[name]


def event(method, path, body=None, path_parameters=None):
    return {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "pathParameters": path_parameters or {},
        "body": None if body is None else json.dumps(body),
    }


def trip_payload():
    return {
        "leg1": {
            "train_id": "A1",
            "from": "Origin",
            "to": "Transfer",
            "sched_dep": NOW + 100,
            "sched_arr_transfer": NOW + 200,
        },
        "leg2": {
            "train_id": "B2",
            "from": "Transfer",
            "to": "Destination",
            "sched_dep": NOW + 300,
            "dest": "Destination",
        },
        "walk_mean": 7,
        "walk_sd": 3,
        "email": "traveller@example.com",
    }


def call(event_data, tables=None):
    return lambda_handler(
        event_data,
        None,
        table_provider=tables,
        now_fn=lambda: NOW,
    )


def test_health_returns_cors_friendly_json():
    response = call(event("GET", "/health"))

    assert response["statusCode"] == 200
    assert response["headers"]["content-type"] == "application/json"
    assert response["headers"]["access-control-allow-origin"] == "*"
    assert json.loads(response["body"]) == {"ok": True}


def test_create_trip_stores_required_fields_and_decimal_numbers():
    trips = FakeTable()
    response = call(
        event("POST", "/trips", trip_payload()),
        FakeTables(TRIPS_TABLE=trips),
    )

    assert response["statusCode"] == 201
    trip_id = json.loads(response["body"])["trip_id"]
    assert trips.put_calls
    item = trips.put_calls[0]
    assert item["trip_id"] == trip_id
    assert item["status"] == "ACTIVE"
    assert item["alert_state"] == "NONE"
    assert item["below_count"] == Decimal("0")
    assert item["next_eval_ts"] == Decimal(str(NOW))
    assert item["ttl"] == Decimal(str(NOW + 300 + 86400))
    assert item["walk_mean"] == Decimal("7")
    assert item["walk_sd"] == Decimal("3")
    assert item["leg1"]["sched_dep"] == Decimal(str(NOW + 100))
    assert item["leg1_train_key"].startswith("A1#")


@pytest.mark.parametrize(
    ("change", "expected_error"),
    [
        (lambda payload: payload["leg2"].update(sched_dep=NOW + 199), "invalid_connection_times"),
        (
            lambda payload: (
                payload["leg1"].update(sched_arr_transfer=NOW - 1),
                payload["leg2"].update(sched_dep=NOW),
            ),
            "departure_not_future",
        ),
        (lambda payload: payload.update(walk_mean=0), "walk_mean_out_of_range"),
        (lambda payload: payload.update(walk_sd=11), "walk_sd_out_of_range"),
        (lambda payload: payload.update(email="not-an-email"), "invalid_email"),
        (lambda payload: payload.pop("walk_sd"), "missing_field"),
    ],
)
def test_create_trip_validation_errors_are_stable(change, expected_error):
    payload = deepcopy(trip_payload())
    change(payload)

    response = call(event("POST", "/trips", payload))

    assert response["statusCode"] == 400
    assert json.loads(response["body"]) == {"error": expected_error}


def test_malformed_json_returns_400():
    response = call(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/trips",
            "body": "{",
        }
    )

    assert response["statusCode"] == 400
    assert json.loads(response["body"]) == {"error": "invalid_json"}


def test_get_trip_includes_latest_observation_and_ten_newest_alerts():
    trip = {
        "trip_id": "trip-1",
        "status": "ACTIVE",
        "leg1": trip_payload()["leg1"],
        "leg1_train_key": "A1#2026-12-18",
        "last_p": Decimal("0.754"),
        "alert_state": "ACT",
    }
    observations = FakeTable(
        query_items=[{"reported_at": Decimal(str(NOW - 25 * 60)), "delay_min": 12}]
    )
    alerts = FakeTable(
        query_items=[
            {
                "ts": Decimal(str(NOW)),
                "level": "WATCH",
                "message": "Connection at risk.",
                "next_service": {
                    "train_id": "T2",
                    "train_name": "Evening Express",
                    "dep_ts": Decimal(str(NOW + 3600)),
                },
            },
            *[
                {"ts": Decimal(str(NOW - i))}
                for i in range(1, 10)
            ],
        ]
    )
    tables = FakeTables(TRIPS_TABLE=FakeTable(item=trip), OBS_TABLE=observations, ALERTS_TABLE=alerts)

    response = call(
        event("GET", "/trips/trip-1", path_parameters={"id": "trip-1"}),
        tables,
    )

    payload = json.loads(response["body"])
    assert response["statusCode"] == 200
    assert payload["trip"]["trip_id"] == "trip-1"
    assert payload["last_p"] == pytest.approx(0.754)
    assert payload["alert_state"] == "ACT"
    assert payload["data_age_min"] == 25
    assert payload["stale"] is True
    assert len(payload["alerts"]) == 10
    assert payload["alerts"][0]["level"] == "WATCH"
    assert payload["alerts"][0]["message"] == "Connection at risk."
    assert payload["alerts"][0]["next_service"] == {
        "train_id": "T2",
        "train_name": "Evening Express",
        "dep_ts": NOW + 3600,
    }
    assert alerts.query_calls[0]["ScanIndexForward"] is False
    assert alerts.query_calls[0]["Limit"] == 10


def test_get_ended_trip_uses_last_eval_ts_for_observation_age():
    trip = {
        "trip_id": "trip-ended",
        "status": "ENDED",
        "last_eval_ts": Decimal(str(NOW - 10 * 60)),
        "leg1": trip_payload()["leg1"],
        "leg1_train_key": "A1#2026-12-18",
    }
    observations = FakeTable(
        query_items=[
            {"reported_at": Decimal(str(NOW - 25 * 60)), "delay_min": 12}
        ]
    )
    alerts = FakeTable()
    tables = FakeTables(
        TRIPS_TABLE=FakeTable(item=trip),
        OBS_TABLE=observations,
        ALERTS_TABLE=alerts,
    )

    response = call(
        event("GET", "/trips/trip-ended", path_parameters={"id": "trip-ended"}),
        tables,
    )

    payload = json.loads(response["body"])
    assert response["statusCode"] == 200
    assert payload["trip"]["status"] == "ENDED"
    assert payload["data_age_min"] == 15
    assert payload["stale"] is False


def test_get_missing_trip_returns_404():
    response = call(
        event("GET", "/trips/missing", path_parameters={"id": "missing"}),
        FakeTables(TRIPS_TABLE=FakeTable()),
    )

    assert response["statusCode"] == 404
    assert json.loads(response["body"]) == {"error": "trip_not_found"}


def test_delete_trip_marks_it_ended_and_returns_204():
    trips = FakeTable(item={"trip_id": "trip-1", "status": "ACTIVE"})
    response = call(
        event("DELETE", "/trips/trip-1", path_parameters={"id": "trip-1"}),
        FakeTables(TRIPS_TABLE=trips),
    )

    assert response["statusCode"] == 204
    assert response["body"] == ""
    assert trips.item["status"] == "ENDED"


def test_start_simulation_stores_scenario_and_start_time():
    trips = FakeTable(item={"trip_id": "trip-1", "status": "ACTIVE"})
    response = call(
        event(
            "POST",
            "/sim/trip-1/start",
            {"scenario": "fog_creep"},
            path_parameters={"id": "trip-1"},
        ),
        FakeTables(TRIPS_TABLE=trips),
    )

    assert response["statusCode"] == 200
    assert trips.item["sim_scenario"] == "fog_creep"
    assert trips.item["sim_start"] == Decimal(str(NOW))


def test_start_simulation_rejects_unknown_scenario():
    response = call(
        event("POST", "/sim/trip-1/start", {"scenario": "unknown"})
    )

    assert response["statusCode"] == 400
    assert json.loads(response["body"]) == {"error": "invalid_scenario"}
