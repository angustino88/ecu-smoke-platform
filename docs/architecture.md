# Architecture

```
test files (YAML) ──> spec/     reads and checks files, puts the layers on top of each other
project, bench    ──> engine/   plan: fills in project data, checks every step before the run
                      engine/   runner: runs steps, decides the verdict, always cleans up
                      steps/    one class for each step: fields, text for people, action
                      bench.py  everything that is connected, switches off at the end
                      safety.py rules for lines, a thread that looks at the supply during the run
                      drivers/  debugger, power supply, IO, remote computer, programs
                      can/      one connection per bus: other ECUs, monitor, bus log
                      uds/      requests, response times, fault memory, keys
                      engine/release.py: compares the run with what the project wants before a release
                      report/   HTML, JSON, JUnit XML, CSV of the measured values, test specification
simulation/           an ECU, a power supply and a relay module without hardware
```

This is the framework. It also works alone, with the command `ecu-smoke`. The server uses the same code to check
tests and pipelines, and the agent uses it to run them, so all three always agree. See [server.md](server.md) for the
way of a run from the page to the bench.

## Layers

The base team, customer teams and project teams each have their own folder. `spec/layers.py` merges their data, and
`Project.origin` keeps who has given each value. `spec/adjust.py` decides what is different in one test.
`spec/explain.py` answers where something comes from, for the command line, the report and the server, so all of them
always say the same. See [layers.md](layers.md).

## Verdicts

| Verdict | Meaning |
|---|---|
| passed | Every check was right |
| failed | The ECU behaved differently |
| error | The bench, a tool or a cable failed. Nothing is known about the ECU |
| canceled | A person stopped the run |
| not set up | Project data or a device is missing |
| skipped | The project has switched the test off, with a reason |
| not run | A test before it has stopped the run, for example BASE |

Only `passed` counts as passed. The exception that a step raises decides: `CheckFailed` is failed, every
other one is error.

The release criteria of a project are something else: they say what is still open before a release, and they never change a
verdict. See [release.md](release.md).

The verdict of a run never changes afterwards. A person can say why a test has failed (software, test, bench, no
problem). This *review* is kept next to the verdict, with name and time.

## Evidence

At the first failure of a test, the runner keeps what the bench looks like at this moment: voltage and current of each
supply, the last 60 messages on the buses with their decoded signals, and the number of error frames. Nothing is sent to the ECU for this, so
looking does not change what is there.

## Rules

- **Wrong files never reach the bench.** The planner checks names of messages, signals, steps, commands
  and all values before power is switched on.
- **Everything is put back.** A step that changes something calls `ctx.undo(...)` first. This runs after
  the test, also after an error, the last change first. After the run the ECU is switched off.
- **Voltage limits** are in the bench file. A voltage outside of them is refused before it is sent.
- **Writing into the ECU** needs an entry in `writable` of the project.
- **Commands on the PC** need a name in `commands` of the project. No shell is used.
- **Python functions** must be in the folder of the project or of a layer. The server only reads their source to check
  the arguments. It never runs them.
- **Every change to a shared test has a reason**, and the report shows it with the team that has decided it.
- **One owner for each device.** Only `CanChannel` opens a CAN interface. The other ECUs, UDS and the
  bus log share it.

## Timing

Python on Windows is not a real-time system. Times are measured with the time stamps of the CAN interface
where that is possible. Checks have a time limit and go on as soon as they are right. The simulated
messages must be measured on the real bench before narrow limits are used.

## What was tested

| Part | How |
|---|---|
| Steps, planner, engine, reports, CAN, ISO-TP, UDS | Automatic tests on the simulated ECU |
| SCPI driver and DP832 profile | Against a simulated DP832 with the commands of its manual |
| Telnet, Toellner profile | Against a stand-in with the commands of the reference tools of the bench |
| Serial relay driver | Against a simulated module |
| Protection, lost devices, self-test | Against the simulated supply and relay, with cut connections |
| `scpi-io` | Against a stand-in for a meter and a load. Not with a real device |
| NI-DAQmx: scaling and PWM | Only against a stand-in for its library |
| Each platform test | `tools/check_defects.py` of the assets breaks the simulated ECU and looks whether the test finds it |
| Web page | Automatic tests in Chromium with real answers of the server: work of a tester, accessibility (axe, WCAG 2.2 AA) of every page in light and dark, phone size |
| Server, agent | Automatic tests with PostgreSQL 18, a real agent process and the simulated ECU: network loss, crash, cancel, questions |
| TRACE32, Vector, NI-DAQmx, SSH, seed-to-key DLL | **Not yet.** Written from the documentation of their libraries |
| Windows | Only in CI, without hardware |
