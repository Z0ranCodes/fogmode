# Fog Mode - project rules

## Mission
Serverless AWS app for AWS Winter Hacks 2026 (track: Fog Mode). Deadline: midnight IST,
Sun 20 Dec 2026. User enters two train legs; app estimates P(connection missed) and sends
tiered alerts (WATCH/WARNING/ACT) plus the next service they could take. Train feed is
SIMULATED: disclose in README, UI footer and demo. Spec: docs/FogMode_Solution_Design_Document.pdf.
Judging: idea/impact, built on AWS, usability, execution (one working feature beats five
half-working), demo video (<3 min). Required stack: EventBridge, Lambda, DynamoDB, SNS.

## Stack
Python 3.12, AWS SAM (template.yaml), HTTP API, ScheduleV2, DynamoDB on-demand, SNS email,
plain HTML/JS UI (no framework, no build). Region ap-south-1. Tests: pytest.

## Layout
src/engine (risk.py, policy.py, nextservice.py, message.py)  pure Python, NO AWS imports
src/api  src/ingest  src/evaluator  (handler.py each)   src/feeds (base.py, simulated.py)
sim/ (generate_days.py, replay.py)  scripts/  tests/  web/  docs/  template.yaml

## HARD RULES
1. NEVER run: sam deploy, sam delete, any `aws` command, git push, rm -rf, pip/npm installs
   other than those in requirements-dev.txt. Tell me the command; I run it.
   Allowed: pytest, python, sam validate --lint, sam build, git status/diff/add/commit.
2. NEVER read, print or create credentials or .env files.
3. Engine v1 (risk.py, policy.py) is frozen. Improvements go in new files behind a flag.
4. DynamoDB: no Python floats; write Decimal(str(x)), convert on read.
5. Store UTC epoch seconds. Minutes only inside engine. IST only in the UI.
6. Every change ships with tests. Show pytest output before saying done.
7. Smallest change that works. No new frameworks. P0 path first:
   create trip -> start scenario -> alerts -> gauge.
8. Never invent numbers. Metrics, charts and cost figures must come from a run I can reproduce.
9. State ambiguous assumptions in one line and continue.
10. End each task with: files changed, how I test, what I must deploy.

## Engine v1 (frozen)
sigma = 2.0 + 1.5*sqrt(age_min); slack_mean = (dep2 - arr1) - mu - walk_mean;
sd = sqrt(sigma^2 + walk_sd^2); P(miss) = Phi(-slack_mean/sd).
Thresholds WATCH .25 / WARNING .50 / ACT .75 times gap multiplier (gap>=120: .6, 60-119: .8,
20-59: 1.0, <20: 1.2; cap .95). Escalate immediately; de-escalate after 2 consecutive readings
below (threshold - 0.10). Stale if latest report older than 20 min.

## Data and API
Tables: trips (PK trip_id; GSI status-index PK status, SK next_eval_ts), observations
(PK train_key, SK reported_at), timetable (PK station_code, SK dep_key), alerts (PK trip_id, SK ts).
TTL attribute: ttl. Routes: POST /trips, GET /trips/{id}, DELETE /trips/{id},
POST /sim/{id}/start, GET /health. Env: TRIPS_TABLE OBS_TABLE TIMETABLE_TABLE ALERTS_TABLE TOPIC_ARN.
Do the conditional update on alert_state BEFORE sns.publish; skip on ConditionalCheckFailed.
Publish with MessageAttributes trip_id.

## Efficiency design (scale requirements)
- Ingest fetches once per DISTINCT train_key across active trips, not once per trip.
- Evaluator queries status-index for ACTIVE trips with next_eval_ts <= now; after each
  evaluation set next_eval_ts adaptively: leg-2 departure >90 min away and level NONE and
  p<0.05 -> +5 min; within 90 min -> +2 min; within 30 min or level != NONE -> +1 min.
- Cache timetable reads per invocation. One JSON log line per evaluation, in CloudWatch
  Embedded Metric Format (metrics: evaluations, alerts_sent, p_miss, data_age_min).

## Definition of done (per phase)
pytest green, sam validate --lint + sam build clean, README/BACKLOG updated, summary given.