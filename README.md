# Fog Mode

**Know early if you'll miss your train connection.**

Fog Mode estimates the probability of missing a two-train connection and gives the traveller an actionable next-service suggestion.

Built for **AWS Winter Hacks 2026** (WeMakeDevs x AWS Builder Center), track **"Fog Mode"**.

> **Simulated data disclosure:** The train feed is simulated, not live railway data, because there is no reliable official live feed. Any demo, user interface and alerting built on this project must disclose that limitation clearly. The same notice appears in the app footer and in the demo video.

---

## Problem

You are travelling by train and have to change trains halfway. Train 1 runs late and you have no idea whether you will still catch Train 2. Train delay updates can be patchy, and a simple delay-versus-slack rule may warn too late or too often.

## What Fog Mode does

1. You enter your two train legs and the change in between.
2. Fog Mode keeps watching how late Train 1 is running.
3. It reports the **probability that you will miss the connection**, accounting for uncertainty in report age and platform-change time.
4. It sends **tiered alerts** and suggests the **next service you could take**.

### Alert levels

| Level | Meaning |
|---|---|
| NONE | No concern right now |
| WATCH | Heads up, the connection might be at risk |
| WARNING | The risk is getting serious |
| ACT | You will very likely miss it, take action now |

Alerts go out as emails (via Amazon SNS) and are also shown in the app's alert history.

---

## Architecture

Every minute, the system checks for new delay reports, works out the chance of a missed connection for each active trip, and sends an alert if the risk has crossed a new level.

```mermaid
flowchart TD
    H[AWS Amplify: static hosting] --> B[Browser: static web app]
    B --> G[API Gateway HTTP API]
    G --> A[Lambda: api]
    A --> T[(DynamoDB: trips, alerts, timetable)]
    S[EventBridge Scheduler: every 1 min] --> I[Lambda: ingest]
    S --> E[Lambda: evaluator]
    I -->|FeedAdapter| O[(DynamoDB: observations)]
    E --> O
    E --> R[Risk engine: P miss + alert policy]
    E -->|conditional update on alert_state| T
    E --> N[SNS topic]
    N --> M[Email subscribers]
    E --> T
```

The HTTP API supports `GET /health`, `POST /trips`, `GET /trips/{id}`, `DELETE /trips/{id}` and `POST /sim/{id}/start`. It stores trips and reads the latest observation and alert history from DynamoDB. The API derives the observation key as `<leg1 train_id>#<UTC date of sched_dep>`.

The AWS SAM stack also defines scheduled ingest and evaluation Lambda functions, DynamoDB tables for trips, observations, timetable and alert history, and an SNS topic. Ingest generates simulated observations for active trips and the evaluator updates their risk level, stores alert history and sends tiered SNS notifications. The risk engine is pure Python (no AWS code inside it), so it can be tested and replayed offline.

All timetable and alert timestamps are stored as **UTC epoch seconds**. Departure times inside alert messages are displayed in **IST (UTC+05:30)**.

### Current status

<!-- TODO: update this table as work lands, and remove or finalise it before submission -->

| Area | State |
|---|---|
| Risk engine v1 and tests | Done |
| SAM stack and API routes | Done and deployed |
| Scheduled ingest and evaluator | Done. Verified end to end on AWS with the `fog_creep` scenario (WATCH, WARNING and ACT alerts, emails received) and the `data_blackout` stale flag |
| `recovery` scenario | Verification in progress |
| Web UI | In progress |
| Web UI hosting | Deployed on AWS Amplify: https://main.d3g1iuu6t35ooj.amplifyapp.com |
| Replay harness and chart | Not started |

### The risk engine (`src/engine`)

1. Estimate how uncertain the delay is. Older reports are less trustworthy, so uncertainty grows with the age of the report.
2. Work out the spare time ("slack") between arriving on Train 1 and Train 2 leaving, after allowing for the walk between platforms.
3. Convert slack and uncertainty into a probability of missing the connection.
4. Compare it with alert thresholds, adjusted by how long the wait for the next service would be.
5. Escalate immediately when risk rises, but only de-escalate after two readings in a row below the threshold, so alerts do not flicker.
6. A delay report older than 20 minutes is marked **stale**, and the app shows a "low confidence" banner.

Engine v1 is **frozen**. Improvements go in new files (for example `risk_v2.py`) behind a flag.

### Simulated scenarios

Delay grows at `FOG_CREEP_RATE = 0.5` minutes per real minute. This accelerated rate is intended to make the change visible during a demo. Scenario minutes are measured from each trip's `sim_start`. About 40% of minutes have no report at random, to mimic patchy data.

| Scenario | What happens |
|---|---|
| `clean` | Train runs roughly on time |
| `fog_creep` | Delay grows steadily over time |
| `data_blackout` | Reports stop between scenario minutes 15 and 40 while the true delay keeps growing |
| `recovery` | Delay rises until scenario minute 30, then shrinks again |

---

## Built on AWS

| Service | Used for |
|---|---|
| API Gateway (HTTP API) | Public API for the web app |
| AWS Lambda | `api`, `ingest` and `evaluator` functions |
| Amazon DynamoDB | Trips, alerts, observations, timetable |
| Amazon EventBridge Scheduler | Runs ingest and evaluator every minute |
| Amazon SNS | Email alerts |
| AWS SAM | Infrastructure as code |
| AWS Amplify | Hosts the static web UI |

---

## Setup

Requires **Python 3.12** (matches the Lambda runtime). Contributors do not need an AWS account to run the tests or build the UI.

```powershell
git clone https://github.com/Z0ranCodes/fogmode.git
cd fogmode
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
```

On Mac or Linux, use `python3` and `source .venv/bin/activate`.

## Tests

```powershell
python -m pytest
```

All tests should pass before you push.

## Web UI

Open `web/index.html` with the VS Code **Live Server** extension. It can run against a local `mock.json` (set `USE_MOCK = true` at the top of `app.js`). To use the deployed API, put its URL (no trailing slash) in the API base URL constant at the top of `app.js` and set `USE_MOCK = false`.

The UI is hosted on AWS Amplify at https://main.d3g1iuu6t35ooj.amplifyapp.com. The API only accepts browser calls from that address and from local Live Server (`127.0.0.1:5500` and `localhost:5500`).

## Replay harness

<!-- TODO: keep this section only if sim/replay.py exists and its output is committed -->

The replay harness runs our alert policy and a naive baseline rule on the same simulated delay traces and compares them.

```bash
python sim/replay.py
```

This regenerates `docs/replay_results.json` and `docs/replay.png`. A fixed random seed is used and no numbers are hard-coded.

## Demo timetable

Set `TIMETABLE_TABLE` to the deployed timetable table and `AWS_DEFAULT_REGION` to `ap-south-1`, then run:

```powershell
python scripts/seed_timetable.py
```

The script seeds the synthetic `HUB` to `DEST` route with 12 services, 30 minutes apart over the next six hours. Each item uses `station_code=HUB`, `dest=DEST`, and `dep_key=<UTC epoch departure seconds>#<train_id>`. Re-run it if the next-service suggestion comes back empty.

The simulated feed is not live railway data.

## Deploy

Deploys are run by the designated lead developer. Announce in the team chat before every deploy, so two people never deploy at once, and use your own IAM credentials, never the root account.

Build and validate locally:

```powershell
sam validate --lint
sam build
```

To deploy, configure the AWS account and region `ap-south-1`, then run:

```powershell
sam deploy --guided
```

After deploying: confirm the SNS email subscriptions, seed the timetable, check CloudWatch logs and verify one test trip end to end.

---

## What we store and for how long

| Table | What it holds | Retention |
|---|---|---|
| `trips` | Trip details (including the email address provided for alerts), alert state and risk | Expires automatically via a TTL field <!-- TODO(Taufiq): confirm exact duration. One test trip had its TTL exactly 24 hours after the leg-2 departure time, confirm in the code --> |
| `observations` | Simulated delay reports | 7 days <!-- TODO(Taufiq): confirm in the code before submission --> |
| `alerts` | Alert history shown in the UI | 7 days (one sampled alert had its TTL exactly 7 days after its timestamp) |
| `timetable` | Synthetic timetable for the demo route | Seeded by script |

No real passenger data, payment data or live railway data is used.

---

## Honest limitations

- Train delays are **simulated**, not live.
- The demo covers one synthetic route.
- The risk model is a simple statistical estimate, not a trained machine-learning model.
- **Alert delivery:** the SNS topic emails every subscriber for every trip. The email address entered with a trip is stored but not yet used to route alerts to that person. Per-trip delivery (SNS filter policies or SES) is the next step.
- Engine v2 ideas are only adopted if they beat v1 on held-out days in the replay harness. <!-- TODO: update after replay results are in -->

## What we would do next

- Per-trip alert delivery, so each traveller only gets their own alerts.
- Connect a real delay feed through the same `FeedAdapter` interface.
- Cover more routes and platforms.
- Trend-adjusted delay and platform-change presets (engine v2).
- More alert channels beyond email.

---

## Contributing

- One branch per task, small pull requests, merged at least daily. Do not push straight to `main`.
- Every change ships with tests. Run `pytest` before every push.
- Never commit secrets (keys, `.env` files, passwords, tokens).
- Engine v1 (`risk.py`, `policy.py`) is frozen.
- Never invent numbers. Metrics and charts must come from a reproducible run.
- DynamoDB: never write Python floats, write `Decimal(str(x))`.

## Team

- **Taufiq J** : AWS account, deployment, submission
- **Maryam**: web UI, README and documentation
- **Mohith**: other task