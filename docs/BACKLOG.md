# Backlog

Status: `[ ]` not done, `[x]` done.

The HTTP API route foundation is implemented. F1 remains open until the trip flow is
connected to the UI and the rest of the P0 journey works end to end.

| ID | Priority | Status | Feature |
|---|---|---|---|
| F1 | P0 | [ ] | Create a trip with two legs, transfer station, schedule, walk profile, and alert email |
| F2 | P0 | [x] | Ingest observations every minute through the feed adapter (simulator by default) |
| F3 | P0 | [x] | Compute connection-miss probability for each active trip |
| F4 | P0 | [x] | Apply WATCH/WARNING/ACT policy with hysteresis and deduplication |
| F5 | P0 | [x] | Suggest the next timetable service after predicted arrival and walking time |
| F6 | P0 | [x] | Send SNS email alerts and store alert history |
| F7 | P0 | [ ] | Provide trip form, live risk meter, and alert history in the web UI |
| F8 | P0 | [x] | Start the clean, fog_creep, data_blackout, and recovery demo scenarios |
| F9 | P1 | [ ] | Add replay harness and compare measured results with a naive baseline |
| F10 | P1 | [ ] | Show a stale-data banner and reduced confidence for reports older than 20 minutes |
| F11 | P1 | [ ] | Support adjustable walk-time profiles |
| F12 | P2 | [ ] | Add Cognito sign-in and per-user trips |
| F13 | P2 | [ ] | Optionally polish alert wording with an LLM without changing its facts |
