# ECU smoke test platform

Tests ECU software on real benches: flashes a finished build, controls power, simulates the CAN bus,
talks UDS, reads and writes variables with TRACE32, and reports the result. People design tests and pipelines on a
web page. Agents on the bench PCs run them.

One set of tests serves many projects: a base team keeps the shared tests, a customer team adds what its customer wants,
and a project team gives only what is special for its ECU. See [layers.md](docs/layers.md).

| Folder | Content |
|---|---|
| `framework/` | Python package `ecu-smoke`: hardware access, steps, test engine, reports, simulation |
| `agent/` | Python package `ecu-smoke-agent`: runs on the PC of a bench and gets its work from the server |
| `backend/` | Server: queue, times, builds, tests, results (FastAPI, PostgreSQL 18, Redis 8) |
| `frontend/` | Web page (React) |
| `infra/`, `docker-compose.yml` | Starts the server |
| `docs/` | See below |

| Guide | For |
|---|---|
| [web.md](docs/web.md) | People who test |
| [layers.md](docs/layers.md) | Base team, customer teams and project teams: how they share tests |
| [writing-tests.md](docs/writing-tests.md), [steps.md](docs/steps.md), [e2e.md](docs/e2e.md) | People who write tests |
| [peripherals.md](docs/peripherals.md) | Pins, ADC, PWM, measuring devices and the CAN bus |
| [release.md](docs/release.md) | Requirements, review of tests, and what a build needs before a release |
| [server.md](docs/server.md), [bench-setup.md](docs/bench-setup.md) | People who run the server or a bench |
| [architecture.md](docs/architecture.md), [extending.md](docs/extending.md) | Developers |

The tests, the project data and the bench files are in the repository `ecu-smoke-assets`.

## Try the server without hardware

```
cp .env.example .env       # POSTGRES_PASSWORD, DEV_LOGIN=true, ASSETS_PATH=../ecu-smoke-assets
docker compose up --build -d
```

Open http://localhost:8080. On the page **Benches**, set up the agent of the bench `simulation`, on this PC:

```
python setup_venv.py             # behind a company proxy: --proxy http://proxy.example.com:8080
.\ecu-smoke-agent register --server http://localhost:8080 --token <token>
.\ecu-smoke-agent run
```

On Linux, the programs are in `.venv/bin`.

## Try only the framework

```
pip install -e "framework[dev]"
cd ../ecu-smoke-assets
ecu-smoke run -t platform -p projects/demo/project.yaml -b benches/simulation.yaml
```

The last line of the output names the report. The simulated ECU runs in the same program, on a virtual
CAN bus. The power supply and the relay module are simulated as servers, so their real drivers run.

## Use it on a bench

Needs Windows and the driver of each device (Vector, TRACE32, NI-DAQmx).

```
python setup_venv.py
.\ecu-smoke check -p project.yaml -b bench.yaml      # who is connected?
.\ecu-smoke validate -t platform -p project.yaml -b bench.yaml
.\ecu-smoke run -t platform -p project.yaml -b bench.yaml --level smoke
```

| Command | What it does |
|---|---|
| `pipeline` | Runs a pipeline file |
| `run` | Runs tests. Writes `report.html`, `result.json`, `junit.xml`, `measurements.csv`, `run.log` and one bus log (BLF) for each bus. `--repeat 20` finds unstable tests |
| `validate` | Checks all files and names what is missing, without a bench |
| `explain` | Shows where each value comes from, which tests use it, and what is changed and why. With the ID of a test: all its steps as they really run |
| `new` | Writes the first files of a project or of a layer, with everything that the tests ask for |
| `check` | Connects to each device and asks who it is |
| `scan` | Lists the CAN channels, serial ports and SCPI devices of this PC, with their settings for a bench file |
| `spec` | Writes the test specification from the test files, also for one project and as HTML |
| `lint` | Checks the test cases as a reviewer would: purpose, method, reference, and whether a test checks anything |
| `trace` | Shows which test checks which requirement, and which one has no test. With `-r result.json` also the results |
| `e2e` | Lists the E2E profiles, or checks the protection of a project with frames from a log |
| `steps` | Lists all steps. `--markdown` writes `docs/steps.md` |
| `schema` | JSON schema of the files, for the help in an editor |

`run` ends with 0 (passed), 1 (not passed) or 2 (wrong files). With `--release`, it ends with 1 also if the release criteria of
the project are not met, such as a test without data or a requirement without a test. See [release.md](docs/release.md).

## Develop

```
pip install -e "framework[dev]" -e "agent[dev]" -e "backend[dev]"
cd framework && pytest     # also in agent/
cd backend && pytest       # needs PostgreSQL, see TEST_DATABASE_URL in tests/conftest.py
cd frontend && npm install && npm test && npm run dev
```

`npm run dev` needs a server on port 8000: `alembic upgrade head`, then `uvicorn app.main:app` in `backend`,
with `DEV_LOGIN=true`, `COOKIE_SECURE=false`, `DATABASE_URL` and `ASSETS_REPOSITORY`. Without Celery, the server does
the background jobs itself.

After a change of the dependencies of the server:
`uv pip compile pyproject.toml --python-version 3.14 --no-emit-package ecu-smoke --no-header -o requirements.lock`

Not tested yet: everything that needs real hardware. See `docs/architecture.md`, **What was tested**.
