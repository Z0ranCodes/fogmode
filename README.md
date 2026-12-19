# Fog Mode

Fog Mode estimates the probability of missing a two-train connection and gives the
traveller an actionable next-service suggestion.

## Problem

Train delay updates can be patchy, and a simple delay-versus-slack rule may warn too
late or too often. Fog Mode reports a probability, accounts for uncertainty in report
age and platform-change time, and uses WATCH, WARNING, and ACT alerts.

## Architecture

The HTTP API supports `GET /health`, `POST /trips`, `GET /trips/{id}`,
`DELETE /trips/{id}`, and `POST /sim/{id}/start`. It stores trips and reads the
latest observation and alert history from DynamoDB. The API derives the observation
key as `<leg1 train_id>#<UTC date of sched_dep>`.

The AWS SAM stack also defines scheduled ingest and evaluation Lambda functions,
DynamoDB tables for trips, observations, timetable and alert history, and an SNS topic.
Ingest generates simulated observations for active trips and the evaluator updates
their risk level, stores alert history and sends tiered SNS notifications. The risk
engine is pure Python. Timetable and alert timestamps remain UTC epoch seconds;
departure times in alert messages are displayed in IST (UTC+05:30).

## Setup

Requires Python 3.12, AWS SAM CLI, and an AWS account configured by the developer.
Install development dependencies with:

```powershell
python -m pip install -r requirements-dev.txt
```

## Tests

```powershell
python -m pytest
```

## Demo timetable

Set `TIMETABLE_TABLE` to the deployed timetable table and `AWS_DEFAULT_REGION` to
`ap-south-1`, then run:

```powershell
python scripts/seed_timetable.py
```

The script seeds the synthetic `HUB` to `DEST` route with 12 services, 30 minutes
apart over the next six hours. Each item uses `station_code=HUB`, `dest=DEST`, and
`dep_key=<UTC epoch departure seconds>#<train_id>`.

The simulated feed is not live railway data. In `fog_creep` and `data_blackout`,
delay grows at `FOG_CREEP_RATE = 0.5` minutes per real minute; this accelerated rate
is intended to make the change visible during a demo. Scenario minutes are measured
from each trip's `sim_start`.

## Deploy

Build and validate locally:

```powershell
sam validate --lint
sam build
```

To deploy, configure the AWS account and region `ap-south-1`, then run
`sam deploy --guided`. Do not deploy until the account, region, and billing budget
have been checked.

## Simulated-data disclosure

The train feed is simulated, not live railway data. Any demo, user interface, and
alerting built on this foundation must disclose that limitation clearly.
