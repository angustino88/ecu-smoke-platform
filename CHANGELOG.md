# Changes

## Not released

**Base team, customer teams and project teams**, see `docs/layers.md`

- Layers: a project stands on the platform tests and on any number of folders above them, such as `customers/oem-a`. Each
  layer has its own version, team, tests, blocks, CAN database and defaults. A project gives only what is special for it
- Tests declare the values and lists that they need, with type, unit, limits, choices and default. A wrong value is found
  before the run
- `adjust` changes a shared test for one customer or project without a copy: values, level, time, owner, more steps.
  `replaces` puts another test or block in its place. Every report shows what is different and why
- `needs` says which versions of the layers and of the framework fit together
- `ecu-smoke explain` shows where each value comes from, and a test with all its steps as it really runs
- `ecu-smoke new project` and `new layer` write files with everything that the tests ask for
- `reference_links`: the IDs of requirements lead to codebeamer, DOORS or your documents
- A failure shows the team that keeps the test

**Before a release**, see `docs/release.md`

- Requirements as a CSV export of codebeamer, DOORS or Excel, with ASIL. `ecu-smoke trace` and the page **Requirements** show
  those without a test
- Release criteria of a project: every test has a result, every requirement has passed, tests are approved, the bench is
  calibrated, real hardware. Accepted deviations with reason, name and last day. `ecu-smoke run --release` for a pipeline
- A test says its method, how it was derived, and whether it is approved. `ecu-smoke lint` checks the test cases themselves
- The report and the test specification show all of this, with the Git commit of the tests and the calibration of the bench

**Pins, peripherals and CAN**, see `docs/peripherals.md`

- **Corrected:** CAN FD frames were always sent with the slow bit rate, also with `data_bitrate`. This counts for the other ECUs,
  for UDS and for `can.send`
- `io.pwm` and `io.pwm_expect` for PWM signals and speed sensors, with the counters of NI devices
- Analog lines with factor, offset and unit
- Driver `scpi-io` for multimeters, electronic loads and generators. Their commands are in the bench file
- `can.errors` counts error frames. After a failure, the report shows those of the last 10 s
- `can.send` can send a classic frame on a bus with CAN FD
- `data_bitrate` without `fd: true` is now an error of the bench file
- The simulated ECU has pins, an ADC and timers, which can be broken too

**Control of the hardware**, see `docs/bench-setup.md`

- **Corrected:** each command to a supply on a raw socket or Telnet waited 40 ms for the one before
- **Corrected:** if a supply could not be switched off at the end of a run, nobody heard about it. Now it is connected again for
  that, and otherwise report, command line and server say that the bench is not safe
- `trip_current` switches the ECU off when it takes too much current, and blocks the bench on the server
- `safety` in the bench file: lines that must never be active together, and the longest time for a line
- `supply.csv` and the report show voltage and current over the whole run
- A supply, IO device or debugger that was lost is connected again before the next test
- `self_test` in the bench file and `ecu-smoke check --self-test` show that relays and cables work
- `power.profile` for the start of an engine and other voltages over time, and `can.gap` for the longest pause of a message
- `power.on` waits until 200 ms have passed since `power.off`. Without it, an ECU can keep its RAM and not start again
- Two lines with the same name in one bench file are now an error

**Test framework**

- `each` runs steps once for each entry of a list, with `${item.value}`. The platform tests use it to check a signal with
  several values. They also follow a fault from its cause to the internal state and then to the DTC
- `python.run` calls a Python function of a project or a layer. Its arguments are checked before the run
- `power.ramp` for slow drops and returns of the supply, `can.load` for the load of a bus, `can.unknown` for messages that
  are not in the database
- The test specification also for one project, with all changes, and as HTML
- `t32.record` and `t32.recorded`: the debugger records variables while other steps run, so a short peak is found
- TRACE32 also with `RCL=NETASSIST`: `protocol: UDP` in the bench file
- Power supply Toellner TOE 8952, and supplies behind Telnet. Profiles can choose a channel and read `*ESR?`
- An output that stays off after switching on, for example because of its protection, is an error of the bench
- `ecu-smoke scan` lists the devices of a PC with their settings for a bench file
- A variable without a number, such as a text, is a clear error

**Web page**

- **Project data** is new: the layers of the project, where each value comes from, the right field for each type with its
  limits, and one table for the rows of all layers. **Missing** shows what is still open
- A shared test can be changed for the project or switched off on its own page, always with a reason
- **Overview → Who has to look**: failures and open reviews of each team. Runs and tests have filters for owner and layer
- Overview: newest result first, small curves in the tiles, failures by component and run, slowest tests, and what the
  benches have done. Each run also as share that passes or as time
- Benches: how many are free, a time line of all benches, runs that wait and why, and a picture of the connections
- Run: one square for each test, also while it goes on, the time that is left, and the tab **Time**
- Menu: what each bench does, how far its run is and if many runs failed in a row, with its last runs when you point
  at it. It fits on a low screen and can be narrow. **Settings** is now the wheel beside your name
- History, requirements, tests, pipelines and the list of runs show shares and times as bars

**Server**

- The answers for project data and tests have the layers, the origin of each value and the changes to shared tests. Each
  result keeps the version of its layer and its owner
- `/api/v1/benches/activity`, and `usual`, `recent` and `components` in the answers for runs, benches, pipelines and the overview

## 0.2.0

**Test framework**

- Every check keeps its measured value with unit and limits, cycle times also as a curve
- Evidence of a failure: supply and the last messages on the buses at this moment
- `junit.xml`, `measurements.csv` and `run.log` next to the report. New report with charts
- `ecu-smoke run --repeat 20` finds unstable tests
- End-to-end protection: all profiles of AUTOSAR R25-11 (1, 2, 4, 5, 6, 7, 8, 11, 22, 44, 76 and those with an
  `m`), usual checksums, and own ones with a formula or a Python function, see `docs/e2e.md`
- `can.message` can also send a wrong data ID, a counter that jumps, a wrong E2E length, and exactly so many wrong frames
- `python setup_venv.py --proxy …` sets up a bench PC with locked versions, also behind a company proxy
- The agent calls a server on the same PC directly, and not through the proxy of the company
- `ecu-smoke e2e` checks the settings with frames from a log and proposes others that fit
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

**Update:** Own checksums move from `PROFILES` in Python into `e2e_profiles` of the project file.
`docker compose up --build -d` changes the database by itself. Update the agents too.

## 0.1.0

First version: framework, platform tests, simulated ECU, server, agent and web page.
