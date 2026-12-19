import json
from decimal import Decimal

from botocore.exceptions import ClientError
from evaluator.handler import lambda_handler as evaluate
from feeds.simulated import SimulatedFeed
from ingest.handler import lambda_handler as ingest


NOW = 1_800_000_000


class FakeTable:
    def __init__(self, items=None, query_items=None, fail_condition=False, events=None):
        self.items = items or []
        self.query_items = query_items or []
        self.fail_condition = fail_condition
        self.events = events if events is not None else []
        self.put_calls = []
        self.query_calls = []
        self.update_calls = []

    def query(self, **kwargs):
        self.query_calls.append(kwargs)
        if kwargs.get("IndexName") == "status-index":
            return {"Items": self.items}
        return {"Items": self.query_items}

    def put_item(self, *, Item):
        self.events.append(("put_item", Item))
        self.put_calls.append(Item)
        return {}

    def update_item(self, **kwargs):
        self.events.append(("update_item", kwargs))
        self.update_calls.append(kwargs)
        if "ConditionExpression" in kwargs:
            if self.fail_condition:
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException"}},
                    "UpdateItem",
                )
            old_state = kwargs["ExpressionAttributeValues"][":old"]
            if self.items[0].get("alert_state") != old_state:
                raise ClientError(
                    {"Error": {"Code": "ConditionalCheckFailedException"}},
                    "UpdateItem",
                )
        names = kwargs["ExpressionAttributeNames"]
        values = kwargs["ExpressionAttributeValues"]
        for assignment in kwargs["UpdateExpression"].removeprefix("SET ").split(", "):
            name, value = (part.strip() for part in assignment.split("=", 1))
            self.items[0][names[name]] = values[value]
        return {"Attributes": self.items[0]}


class FakeTables:
    def __init__(self, **tables):
        self.tables = tables

    def __call__(self, name):
        return self.tables[name]


class FakeFeed:
    def __init__(self):
        self.calls = []

    def get_report(self, trip_id, scenario, minute):
        self.calls.append((trip_id, scenario, minute))
        return 2.25


class FakeSNS:
    def __init__(self, events=None):
        self.events = events if events is not None else []
        self.calls = []

    def publish(self, **kwargs):
        self.events.append(("publish", kwargs))
        self.calls.append(kwargs)
        return {}


def _trip(trip_id="trip-1"):
    arrival = NOW + 600
    return {
        "trip_id": trip_id,
        "status": "ACTIVE",
        "alert_state": "NONE",
        "below_count": Decimal("0"),
        "next_eval_ts": Decimal(str(NOW)),
        "leg1": {
            "train_id": "TRAIN-A",
            "from": "START",
            "to": "HUB",
            "sched_dep": Decimal(str(NOW + 100)),
            "sched_arr_transfer": Decimal(str(arrival)),
        },
        "leg2": {
            "train_id": "TRAIN-B",
            "from": "HUB",
            "to": "DEST",
            "dest": "DEST",
            "sched_dep": Decimal(str(arrival + 20 * 60)),
        },
        "leg1_train_key": "TRAIN-A#2026-12-19",
        "walk_mean": Decimal("5"),
        "walk_sd": Decimal("3"),
    }


def _evaluate(trip, now, observations=None, services=None, *, fail_condition=False):
    events = []
    trips = FakeTable(
        items=[trip], fail_condition=fail_condition, events=events
    )
    obs = FakeTable(query_items=observations or [], events=events)
    timetable = FakeTable(query_items=services or [], events=events)
    alerts = FakeTable(events=events)
    sns = FakeSNS(events)
    result = evaluate(
        {},
        None,
        table_provider=FakeTables(
            TRIPS_TABLE=trips,
            OBS_TABLE=obs,
            TIMETABLE_TABLE=timetable,
            ALERTS_TABLE=alerts,
        ),
        sns_client=sns,
        now_fn=lambda: now,
    )
    return result, trips, obs, timetable, alerts, sns, events


def test_simulated_feed_is_deterministic_and_blackout_suppresses_reports():
    feed = SimulatedFeed()
    report = feed.get_report("demo-trip", "fog_creep", 9)

    assert report == feed.get_report("demo-trip", "fog_creep", 9)
    assert feed.get_report("demo-trip", "data_blackout", 15) is None
    assert feed.get_report("demo-trip", "data_blackout", 40) is None


def test_ingest_fetches_once_per_train_key_and_writes_decimal_observation(capsys):
    first = _trip("trip-b")
    second = _trip("trip-a")
    second["sim_scenario"] = "clean"
    first["sim_scenario"] = "fog_creep"
    first["sim_start"] = Decimal(str(NOW - 5 * 60))
    second["sim_start"] = Decimal(str(NOW - 5 * 60))
    first["leg2"]["sched_dep"] = Decimal(str(NOW + 1000))
    second["leg2"]["sched_dep"] = Decimal(str(NOW + 1000))
    expired = _trip("expired")
    expired["sim_scenario"] = "clean"
    expired["sim_start"] = Decimal(str(NOW - 60))
    expired["leg2"]["sched_dep"] = Decimal(str(NOW - 1))
    trips = FakeTable(items=[first, second, expired])
    observations = FakeTable()
    feed = FakeFeed()

    result = ingest(
        {},
        None,
        table_provider=FakeTables(TRIPS_TABLE=trips, OBS_TABLE=observations),
        feed_adapter=feed,
        now_fn=lambda: NOW,
    )

    assert result == {"trains_checked": 1, "observations_written": 1}
    assert feed.calls == [("trip-a", "clean", 5)]
    item = observations.put_calls[0]
    assert item["train_key"] == "TRAIN-A#2026-12-19"
    assert item["delay_min"] == Decimal("2.25")
    assert item["reported_at"] == Decimal(str(NOW))
    assert item["ttl"] == Decimal(str(NOW + 7 * 86400))
    assert item["source"] == "SIM"
    assert trips.query_calls[0]["IndexName"] == "status-index"
    log_lines = capsys.readouterr().out.strip().splitlines()
    assert len(log_lines) == 1
    assert json.loads(log_lines[0]) == {
        "active_trips": 3,
        "train_keys": 1,
        "observations_written": 1,
    }


def test_evaluator_sends_each_escalation_once_and_handles_empty_timetable(
    monkeypatch, capsys
):
    monkeypatch.setenv("TOPIC_ARN", "arn:example:alerts")
    trip = _trip()
    alerts_sent = []
    sns_sent = []
    log_lines = []

    for index, delay in enumerate((13, 15, 18, 18)):
        now = NOW + index * 60
        trip["next_eval_ts"] = Decimal(str(now))
        observation = {
            "reported_at": Decimal(str(now)),
            "delay_min": Decimal(str(delay)),
        }
        result, trips, _, timetable, alerts, sns, _ = _evaluate(
            trip, now, [observation]
        )
        alerts_sent.extend(alerts.put_calls)
        sns_sent.extend(sns.calls)
        assert result["evaluations"] == 1
        assert isinstance(trips.items[0]["last_p"], Decimal)
        assert trips.items[0]["last_eval_ts"] == Decimal(str(now))
        assert trips.items[0]["next_eval_ts"] == Decimal(str(now + 60))
        assert timetable.query_calls
        assert len(sns.calls) == len(alerts.put_calls)
        log_lines.append(capsys.readouterr().out.strip())

    assert [item["level"] for item in alerts_sent] == ["WATCH", "WARNING", "ACT"]
    assert [item["next_service"] for item in alerts_sent] == [None, None, None]
    assert [item["Subject"] for item in sns_sent] == [
        "Fog Mode: WATCH - connection at risk",
        "Fog Mode: WARNING - connection at risk",
        "Fog Mode: ACT - connection at risk",
    ]
    assert all(len(item["Subject"]) <= 100 for item in sns_sent)
    assert all(item["Subject"].isascii() for item in sns_sent)
    assert [json.loads(line)["level"] for line in log_lines] == [
        "WATCH",
        "WARNING",
        "ACT",
        "ACT",
    ]
    assert all(len(line.splitlines()) == 1 for line in log_lines)


def test_conditional_alert_failure_sends_nothing_but_updates_evaluation_fields(
    monkeypatch, capsys
):
    monkeypatch.setenv("TOPIC_ARN", "arn:example:alerts")
    trip = _trip()
    result, trips, _, _, alerts, sns, _ = _evaluate(
        trip,
        NOW,
        [{"reported_at": Decimal(str(NOW)), "delay_min": Decimal("13")}],
        fail_condition=True,
    )

    assert result == {"evaluations": 1, "alerts_sent": 0}
    assert trips.items[0]["alert_state"] == "NONE"
    assert trips.items[0]["last_eval_ts"] == Decimal(str(NOW))
    assert trips.items[0]["next_eval_ts"] == Decimal(str(NOW + 60))
    assert alerts.put_calls == []
    assert sns.calls == []
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def test_evaluator_persists_deescalated_state_after_two_low_readings(capsys):
    trip = _trip()
    trip["alert_state"] = "WARNING"
    trip["below_count"] = Decimal("0")
    for index in range(2):
        now = NOW + index * 60
        trip["next_eval_ts"] = Decimal(str(now))
        result, trips, _, _, alerts, sns, _ = _evaluate(
            trip,
            now,
            [{"reported_at": Decimal(str(now)), "delay_min": Decimal("0")}],
        )
        assert result["alerts_sent"] == 0
        assert alerts.put_calls == []
        assert sns.calls == []
        if index == 0:
            assert trips.items[0]["alert_state"] == "WARNING"
            assert trips.items[0]["below_count"] == Decimal("1")
        else:
            assert trips.items[0]["alert_state"] == "NONE"
            assert trips.items[0]["below_count"] == Decimal("0")
        capsys.readouterr()


def test_trip_ends_after_departure_without_sending_alert(capsys):
    trip = _trip()
    departure = int(trip["leg2"]["sched_dep"]) - 1
    result, trips, _, _, alerts, sns, _ = _evaluate(
        trip,
        departure + 1,
        [{"reported_at": Decimal(str(departure)), "delay_min": Decimal("30")}],
    )

    assert result["evaluations"] == 1
    assert trips.items[0]["status"] == "ENDED"
    assert trips.items[0]["last_eval_ts"] == Decimal(str(departure + 1))
    assert alerts.put_calls == []
    assert sns.calls == []
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def test_stale_alert_includes_low_confidence_and_next_service(monkeypatch):
    monkeypatch.setenv("TOPIC_ARN", "arn:example:alerts")
    trip = _trip()
    trip["leg2"]["sched_dep"] = Decimal(str(NOW + 1800))
    service = {
        "departure_ts": NOW + 4000,
        "train_id": "ALT-1",
        "train_name": "Alternative",
        "dest": "DEST",
    }
    _, _, _, _, alerts, sns, events = _evaluate(
        trip,
        NOW,
        [
            {
                "reported_at": Decimal(str(NOW - 21 * 60)),
                "delay_min": Decimal("30"),
            }
        ],
        [service],
    )

    message = alerts.put_calls[0]["message"]
    assert alerts.put_calls[0]["next_service"] == {
        "train_id": "ALT-1",
        "train_name": "Alternative",
        "dep_ts": Decimal(str(NOW + 4000)),
    }
    assert "Low confidence" in message
    assert "Alternative" in message
    assert "next" in message.lower()
    assert sns.calls[0]["Message"] == message
    assert sns.calls[0]["Subject"] == (
        f"Fog Mode: {alerts.put_calls[0]['level']} - connection at risk"
    )
    alert_update_index = next(
        index
        for index, (event, kwargs) in enumerate(events)
        if event == "update_item" and "ConditionExpression" in kwargs
    )
    assert alert_update_index < next(
        index for index, (event, _) in enumerate(events) if event == "put_item"
    )
    assert "trip_id" in sns.calls[0]["MessageAttributes"]
