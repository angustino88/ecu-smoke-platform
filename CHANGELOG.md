# Changes

## 0.2.0

**Test framework**

- Every check keeps its measured value with unit and limits, cycle times also as a curve
- Evidence of a failure: supply and the last messages on the buses at this moment
- `junit.xml`, `measurements.csv` and `run.log` next to the report. New report with charts
- `ecu-smoke run --repeat 20` finds unstable tests
- Tests have an owner and tags. `ecu-smoke run … tag:lamp` chooses them

**Server**

- Review of a failure: cause, comment and ticket, with name and time. The result never changes
- Comparison of two runs, statistics, trends, requirements with their results
- Only the failed tests again
- Pages and filters for the list of runs
- `/api/ready`, `/api/metrics` for Prometheus, `LOG_JSON`, a number for each request
- One result for a test that runs in two stages: the worse one

**Web page**

- New: overview, requirements, measured values, history and trend of a test, search with `Ctrl K`
- Run page with the failures first, review, comparison and evidence
- Editor for YAML with colors and mistakes. Steps can be dragged. Versions show what has changed
- Light and dark, phone size, everything with the keyboard, checked for WCAG 2.2 AA
- Real addresses instead of `#`. Old links to a page with `#` open the overview

**Update:** `docker compose up --build -d` changes the database by itself. Update the agents too.

## 0.1.0

First version: framework, platform tests, simulated ECU, server, agent and web page.
