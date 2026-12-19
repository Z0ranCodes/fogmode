# Fog Mode - Developer Handoff

**Event:** AWS Winter Hacks 2026 (WeMakeDevs x AWS Builder Center), track "Fog Mode"
**Hard deadline:** midnight IST, Sunday 20 Dec 2026 (internal target: submit by noon Sunday)
**Code freeze:** Saturday 19 Dec, 11 PM IST. After that: bug fixes, README, video, submission only.
**Lead:** Taufiq J (owns AWS account, deploys, submission)

Read this file first, then `docs/FogMode_Solution_Design_Document.pdf` (sections 1-5, then your own work package).

---

## 1. What we are building (30 seconds)

A traveller enters two train legs with a change in between. Fog Mode estimates the probability the connection is missed, and sends tiered alerts (WATCH / WARNING / ACT) with the next service they could take. Train data is **simulated** (no reliable official live feed), and we say so in the README, the UI footer and the video.

The centrepiece is the **risk engine** (`src/engine`) plus a **replay harness** that proves our alert policy beats a naive rule on the same simulated delay traces.

Judging criteria: idea and impact, built on AWS, design and usability, execution (one working feature beats five half-working), demo video (under 3 minutes).

## 2. Status

| Area | State |
|---|---|
| Risk engine v1 (`risk.py`, `policy.py`, `nextservice.py`, `message.py`) + 15 tests | Done |
| SAM template (HTTP API, 4 DynamoDB tables, SNS, 3 Lambdas, 1-minute schedules) | Done, deployed |
| API routes (`/health`, `/trips`, `/trips/{id}`, `/sim/{id}/start`) | Done, lead is verifying |
| Simulator, ingest, evaluator, timetable seed (Phase C) | Not started |
| Web UI | Not started |
| Replay harness and chart | Not started |
| README, architecture diagram, write-up, demo video | Not started |

## 3. Rules (please follow all of them)

1. **Only the lead deploys to AWS.** Nobody else needs AWS credentials. Do not run `sam deploy`, `sam delete` or any `aws` command. Everything in work packages A-E can be built and tested locally.
2. **Never commit secrets:** no access keys, `.env` files, passwords or tokens. If you ever paste a key anywhere by mistake, tell the lead immediately.
3. **One branch per task, small pull requests,** merged to `main` at least daily. Do not push straight to `main`.
4. **Every change ships with tests.** Run `pytest` before every push. Do not merge red tests.
5. **Engine v1 is frozen:** do not change formulas, thresholds or hysteresis in `risk.py` / `policy.py`. Improvements go in new files (e.g. `risk_v2.py`) behind a flag.
6. **Never invent numbers.** Metrics, charts and cost figures must come from a run anyone can reproduce.
7. **P0 first:** create trip -> start scenario -> alerts -> risk gauge. Nothing else matters until that works end to end.
8. **DynamoDB:** never write Python floats, write `Decimal(str(x))`. **Time:** store UTC epoch seconds; use minutes only inside the engine; show IST only in the UI.
9. **If blocked for more than 20 minutes, say so in the team chat.**

## 4. Set up your machine (no AWS needed)

Windows PowerShell (Mac/Linux: use `python3` and `source .venv/bin/activate`):

```
git clone <REPO_URL>
cd fogmode
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

You should see all tests passing. If activation is blocked: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.
Python **3.12** is required (it matches the Lambda runtime).

Daily routine: `git pull`, create a branch (`git checkout -b yourname/task`), code, `pytest`, `git add .`, `git commit -m "what you did"`, `git push -u origin yourname/task`, open a pull request.

If you use an AI coding assistant, the repo rules are in `.github/copilot-instructions.md` (also copy to `AGENTS.md` for Codex). Read the diff of anything it writes. You are responsible for understanding your code.

## 5. Architecture in one picture

```
Browser (static web app)
   |
API Gateway (HTTP API) --> Lambda "api" --> DynamoDB: trips, alerts, timetable
                                                  ^
EventBridge Scheduler (every 1 min)               |
   +--> Lambda "ingest"    --(FeedAdapter)--> DynamoDB: observations
   +--> Lambda "evaluator" --> engine (pure Python: P(miss) + alert policy)
            conditional update on trips.alert_state (one winner)
            --> SNS topic --> email subscribers
            --> DynamoDB: alerts (history shown in the UI)
```

Engine v1 (frozen): `sigma = 2.0 + 1.5*sqrt(age_min)`, `slack_mean = (dep2 - arr1) - mu - walk_mean`, `sd = sqrt(sigma^2 + walk_sd^2)`, `P(miss) = Phi(-slack_mean / sd)`.
Policy: thresholds WATCH 0.25 / WARNING 0.50 / ACT 0.75 times a gap multiplier (next service gap >= 120 min: 0.6; 60-119: 0.8; 20-59: 1.0; < 20: 1.2; cap 0.95). Escalate immediately; de-escalate only after two consecutive readings below (threshold - 0.10). A report older than 20 minutes is "stale".

## 6. Data contracts (verify against `src/` before relying on them)

Times are UTC epoch seconds. Item fields:

- **trips** (PK `trip_id`; GSI `status-index`: PK `status`, SK `next_eval_ts`): `email`, `leg1{train_id, from, to, sched_dep, sched_arr_transfer}`, `leg2{train_id, from, to, sched_dep, dest}`, `walk_mean`, `walk_sd`, `status` (ACTIVE/ENDED), `alert_state` (NONE/WATCH/WARNING/ACT), `below_count`, `last_p`, `last_eval_ts`, `next_eval_ts`, `sim_scenario`, `sim_start`, `ttl`.
- **observations** (PK `train_key` = `train_id#service_date`, SK `reported_at`): `delay_min`, `source` (SIM), `ttl`.
- **timetable** (PK `station_code`, SK `dep_key` = `dep_ts#train_id`): `train_id`, `train_name`, `dest`, `platform`, `sched_dep`.
- **alerts** (PK `trip_id`, SK `ts`): `level`, `p_miss`, `message`, `next_service`, `data_age_min`, `ttl`.

Environment variables for Lambdas: `TRIPS_TABLE`, `OBS_TABLE`, `TIMETABLE_TABLE`, `ALERTS_TABLE`, `TOPIC_ARN`.
Agree `service_date` format (suggested: `YYYY-MM-DD` in UTC) in the team chat before writing ingest and the evaluator.

API routes: `GET /health`, `POST /trips`, `GET /trips/{id}`, `DELETE /trips/{id}`, `POST /sim/{id}/start` with body `{"scenario": "clean | fog_creep | data_blackout | recovery"}`.

## 7. Work packages

Packages A-E need **no AWS access**. Packages are independent unless stated.

### A. Web UI (Frontend owner) - P0

Build `web/index.html`, `app.js`, `styles.css`. Plain HTML/JS, no framework, no build step.
- Trip form pre-filled with the demo route; **Start fog scenario** button.
- Gauge showing P(miss) as a percentage, coloured by level (NONE / WATCH / WARNING / ACT).
- Alert history list; next-service suggestion; "low confidence" banner when `stale` is true.
- Footer text: "Simulated train data". Times shown in IST. Mobile friendly, clean and simple.
- Poll `GET /trips/{id}` every 15 seconds. Put the API base URL in **one constant** at the top of `app.js`.

**You can start today without the backend:** add a `USE_MOCK` flag and a local `mock.json` that mimics the response. Read `src/api/handler.py` and its tests first, then copy the real response field names into your mock. Illustrative shape only (field names may differ, check the handler):

```json
{
  "trip_id": "demo-123",
  "alert_state": "WARNING",
  "last_p": 0.62,
  "data_age_min": 4,
  "stale": false,
  "alerts": [
    {"ts": 1766000000, "level": "WATCH", "p_miss": 0.31, "message": "...", "next_service": {"train_id": "T7", "dep_ts": 1766004000}}
  ]
}
```

Open `web/index.html` with the VS Code Live Server extension to preview.
**Done when:** a stranger can create a trip, start the scenario, and watch the gauge change in under 60 seconds (mock mode first, then the real API once the lead gives you the URL).

### B. Replay harness and evaluation chart (Backend A) - P1, the "technical depth" proof

Pure Python, uses `src/engine` as-is.
- `sim/generate_days.py`: 300 synthetic days with random delay growth, report gaps, window size and gap to the next service. Fixed random seed.
- `sim/replay.py`: label ground-truth misses, then run two policies on every day: our engine, and a naive baseline (alert once when reported delay > slack minus walk mean).
- Output per policy: share of true misses warned before they happen, median minutes of warning, share of alerts on journeys that turned out fine.
- Save `docs/replay_results.json` and `docs/replay.png` (matplotlib is in `requirements-dev.txt`). **Nothing hard-coded: all numbers come from the run.**
- Tests: determinism with the seed; the naive baseline behaves as described.

**Done when:** `python sim/replay.py` regenerates the JSON and the chart, and the chart shows both policies side by side.

### C. Simulator, ingest and evaluator code (Backend B) - P0

Write the code against **stubbed tables** so it can be tested locally; the lead will deploy it.
- `src/feeds/simulated.py`: scenarios `clean`, `fog_creep` (about +2 min delay per 10 min), `data_blackout` (no reports from minute 15 to 40 while the true delay keeps growing), `recovery` (rises then shrinks). Deterministic per trip (seed = trip_id + minute). About 40 percent of minutes give no report. Gaussian noise, sd about 0.8 min.
- `src/ingest/handler.py`: for ACTIVE trips with a `sim_scenario`, fetch **once per distinct train_key**, write to observations with a 7-day `ttl`. Skip trips whose leg-2 departure has passed.
- `src/evaluator/handler.py`: per ACTIVE trip, read the latest observation, compute age and stale flag, `p_miss`, gap from the timetable, `next_state`; on notify, do the **conditional update on `alert_state` first**, then write the alert row, then `sns.publish` (with `MessageAttributes` `trip_id`). On `ConditionalCheckFailedException` skip silently. End trips after leg-2 departure. One JSON log line per evaluation: `{trip, p, level, age_min, stale}`.
- `scripts/seed_timetable.py`: synthetic timetable for one demo route (HUB to DEST, 8+ services over 6 hours).
- Tests: simulator determinism, ingest dedupe, one alert per level, conditional-write failure sends nothing, trip ends after departure.

**Done when:** `pytest` is green and the lead confirms the fog scenario sends WATCH, WARNING and ACT emails on the deployed stack.

### D. README, diagrams and write-up (Docs owner) - P0 for submission

- `README.md`: problem, architecture, how to run tests, how to run the replay, how to deploy (lead's commands), the simulated-data disclosure, what is stored and for how long.
- Architecture diagram (draw.io, Excalidraw or Mermaid) saved as `docs/architecture.png`.
- Submission write-up (what, why, how, what AWS does, what we would do next) and the demo video script (see section 16 of the design PDF for the timings).
- Check the exact submission fields on the event page and keep a checklist in `docs/SUBMISSION.md`.

### E. Engine v2, optional (Backend A, only after B is done) - P2

New file `src/engine/risk_v2.py`, v1 stays untouched: trend-adjusted delay (least-squares slope over the last 5 observations in 30 minutes, clipped), extra uncertainty with forecast horizon, platform-change presets. Adopt it as default **only if it beats v1 on held-out days** in the replay harness; otherwise keep v1 and say so honestly.

### F. Lead only (needs AWS)

Deploy (`sam build`, `sam deploy`), confirm SNS email subscriptions, seed the timetable, check CloudWatch logs, host the UI on Amplify, tighten CORS to the final URL, budget alarm, secure the AWS account, record and submit the video.

## 8. Timeline (IST)

| When | Goal |
|---|---|
| Fri 18 Dec (today) | Everyone cloned, tests passing. A: UI against mock. B: generator and baseline. C: simulator and handler code with tests. D: README skeleton and diagram. |
| Fri night | C merged and deployed by lead; first fog scenario email received. |
| Sat 19 Dec | A: UI connected to the real API. B: chart produced. Stranger test. First video take. **Code freeze 11 PM.** |
| Sun 20 Dec | Bug fixes only, README final, final video, submit by noon. Buffer until midnight. |

## 9. Definition of done (for any pull request)

- `pytest` passes locally; new behaviour has tests.
- No secrets, no hard-coded numbers, no floats written to DynamoDB.
- The change is the smallest that works; no new frameworks.
- The PR description says what changed, how to test it, and whether the lead must deploy anything.

## 10. If something goes wrong

- Tests fail after pulling: `git pull`, re-activate the venv, `pip install -r requirements-dev.txt`.
- Merge conflict: ask the lead before force-pushing anything.
- Anything touching AWS: stop and message the lead. Do not try to fix it yourself.
