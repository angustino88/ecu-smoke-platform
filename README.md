# ECU smoke test platform

Tests ECU software on real benches: flashes a finished build, controls power, simulates the CAN bus,
talks UDS, reads and writes variables with TRACE32, and reports the result.

| Folder | Content |
|---|---|
| `framework/` | Python package `ecu-smoke`: hardware access, steps, test engine, reports, simulation |
| `docs/` | How it is built, how to write tests, how to add steps and drivers |

The tests, the project data and the bench files are in the repository `ecu-smoke-assets`.

## Try it without hardware

```
pip install -e "framework[dev]"
cd ../ecu-smoke-assets
ecu-smoke run -t platform -p projects/demo/project.yaml -b benches/simulation.yaml
```

The last line of the output names the report. The simulated ECU runs in the same program, on a virtual
CAN bus. The power supply and the relay module are simulated as servers, so their real drivers run.

## Use it on a bench

Needs Windows, Python 3.14, and the driver of each device (Vector, TRACE32, NI-DAQmx).

```
pip install -e "framework[bench]"
ecu-smoke check -p project.yaml -b bench.yaml      # who is connected?
ecu-smoke validate -t platform -p project.yaml -b bench.yaml
ecu-smoke run -t platform -p project.yaml -b bench.yaml --level smoke
```

| Command | What it does |
|---|---|
| `run` | Runs tests. Writes `report.html`, `result.json` and one bus log (BLF) for each bus |
| `validate` | Checks all files and names what is missing, without a bench |
| `check` | Connects to each device and asks who it is |
| `spec` | Writes the test specification from the test files |
| `steps` | Lists all steps. `--markdown` writes `docs/steps.md` |
| `schema` | JSON schema of the files, for the help in an editor |

`run` ends with 0 (passed), 1 (not passed) or 2 (wrong files).

## Develop

```
cd framework
ruff check . && ruff format --check .
pytest
```

Not tested yet: everything that needs real hardware. See `docs/architecture.md`, **What was tested**.
