# Write tests

A test is a list of steps in a YAML file. `ecu-smoke steps` lists all steps, and [steps.md](steps.md)
has their fields. How tests are shared between projects is in [layers.md](layers.md).

```yaml
tests:
  - id: BCM-LOCK-001
    title: A lock request reaches the door control
    level: smoke                # or full
    objective: Why this test exists
    methods: [interface]
    design: [requirements-analysis]
    steps:
      - can.signal: {message: BodyCmd, signal: LockReq, value: 1}
      - t32.expect: {variable: DoorCtrl_State, equals: 2, within: 500ms}
```

| Field | Meaning |
|---|---|
| `id` | Capital letters and three digits at the end. It never changes |
| `component` | For the report. Empty: the first part of the ID |
| `level` | `smoke` runs in every test, `full` only in the full one |
| `methods`, `design` | What kind of test it is, and how its values were found. See [release.md](release.md) |
| `status` | `draft`, or `approved` after a review |
| `references` | IDs of the requirements that it checks. They stay in codebeamer, DOORS or your documents. With `reference_links` in the project, the pages link to them |
| `owner` | Person or team that keeps the test up to date. Empty: the team of its layer |
| `replaces` | Test of a layer below that this one replaces |
| `tags` | To choose tests: `ecu-smoke run … tag:lamp`, or `only: tag:lamp` in a pipeline |
| `data` | More about the project data that it needs, for the test specification |
| `for_each` | Name of a list of the project. The test runs once for each row |
| `smoke_if` | Field of a row that also puts this row into the smoke test |
| `setup`, `teardown` | Steps before and after. `teardown` runs also after an error |
| `before_each: false` | Without the common start of the test set |
| `timeout` | Longest time of the whole test. Empty: `2min` |

## Values

| Text | Meaning |
|---|---|
| `${start_time}` | From `values` of the project |
| `${row.dtc}` | From the current row of `for_each` |
| `${build.sw_version}` | From the build |
| `${input.level}` | Input of a block |
| `${item.value}` | From the current entry of `each` |
| `${saved.before}` | Kept by a step before, with `save: before` |
| `22 ${row.did:04X}` | A number as four hex digits |
| `${row.debounce} + 200ms`, `* 0.5` | Works for times |
| `${row.confirm} - 1` | Works for `times` of `repeat` |

A value that the project does not have makes the test "not set up". It never counts as passed.

A test that others share says in `parameters` and `lists` what it needs, with type, unit and limits. See
[layers.md](layers.md), **What tests need**. Then a wrong value is found before the run.

Times always need a unit. The words `on`, `off`, `yes` and `no` mean true and false in YAML, so put them
in quotes.

## Checks

`within` is the longest time until the value must be right, and the test goes on at once when it is.
`holds` is how long it must stay right. Do not use `wait` before a check.

The checks keep every measured value with its unit and its limits: cycle times, response times, currents, variables.
The report shows them, `measurements.csv` has them for Excel, and the page shows how they change from build to
build. So give a check its real limits: a value that comes close to them is visible before it fails.

## Short events

`t32.expect` reads a variable about every 10 ms, and only while this step runs. A peak between two steps stays unseen.
`t32.record` lets the debugger read up to 16 variables while the next steps run, and `t32.recorded` checks every value:

```yaml
- t32.record: {variables: [Motor_Current, Motor_Off], period: 5ms}
- can.signal: {message: BodyCmd, signal: LockReq, value: 1}
- wait: 500ms
- t32.recorded: {variable: Motor_Current, max: 20}         # never higher, not even once
- t32.recorded: {variable: Motor_Off, reaches: 1}          # was 1 at least once
```

The first `t32.recorded` ends the recording. A recording takes at most 10 minutes. It still sees only what is there at
the moment of a sample: the result names the longest distance between two of them.

## Wrong messages

`can.message` stops a message or sends it with a wrong checksum, counter, data ID or length, also for an exact number
of frames. [e2e.md](e2e.md) has the errors and how a project describes the protection of its messages.

## Pins

`io.set`, `io.expect`, `io.pwm` and `io.pwm_expect` use the lines of the bench file. [peripherals.md](peripherals.md) has the
devices and examples.

## Is a test stable?

A test that sometimes fails costs more than it finds. Repeat a new test before others use it:

```
ecu-smoke run -t tests -p project.yaml -b bench.yaml BCM-LOCK-001 --repeat 20
```

The end of the output names each test that did not have the same result every time.

## Several values in one test

`for_each` makes a test of its own for each row. `each` runs steps for each entry inside one test, such as several values of
one signal:

```yaml
- each:
    of: "${row.values}"              # a list of the project, or written here: [{value: 1}, {value: 300}]
    title: "Speed = ${item.value}"   # for the report
    steps:
      - can.signal: {message: VehicleSpeed, signal: Speed, value: "${item.value}"}
      - t32.expect: {variable: Vehicle_Speed, equals: "${item.expected}", tolerance: 0.01, within: 200ms}
```

Each value must differ from the one before by more than the tolerance, and the first one from the start value. Else the check
is right although nothing has arrived.

## Blocks

Steps that several tests share:

```yaml
blocks:
  door.lock:
    description: Lock with value ${input.value}
    inputs: {value: 1}          # null: must be given
    steps:
      - can.signal: {message: BodyCmd, signal: LockReq, value: "${input.value}"}
tests:
  - id: BCM-LOCK-002
    title: Double lock
    steps:
      - use: {block: door.lock, value: 2}
```

## When no step can do it

`python.run` calls a function of the project or of a layer. Its first argument is the run, the others are yours:

```python
# python/sensors.py
from ecu_smoke.errors import CheckFailed


def agree(ctx, first: str, second: str, difference: float = 0.0):
    read = ctx.bench.debugger.read
    found = abs(read(first) - read(second))
    ctx.measure(f"{first} - {second}", found, "", high=difference)
    if found > difference:
        raise CheckFailed(f"{first} and {second} differ by {found}")
    return f"differ by {found}"
```

```yaml
- python.run:
    title: Compare both sensors of the pedal
    function: "python/sensors.py:agree"
    arguments: {first: Pedal_1, second: Pedal_2, difference: 0.5}
```

The arguments are checked before the run. The function runs only on the bench, never on the server, and its file has to
be in Git. If several projects need it, make a step of it: [extending.md](extending.md).

## Write variables

The software overwrites most variables in its next cycle. Write a calibration value or a test override
that the software only reads, and add its name to `writable` in the project.
