# Add steps, drivers and libraries

| You need | Use |
|---|---|
| Something once, for one project or customer | `python.run`, see [writing-tests.md](writing-tests.md) |
| The same steps in several tests | A block, see [writing-tests.md](writing-tests.md) |
| A new kind of step for many projects | A step in a package, below |
| Another device | A profile or a driver, below |

## A step

```python
# my_package/steps.py
from ecu_smoke.errors import CheckFailed
from ecu_smoke.steps import Step, step


@step("lamp.expect")
class LampExpect(Step):
    """Checks the brightness of a lamp"""

    line: str
    min: float

    def needs(self, project):
        return {f"line:{self.line}"}

    def run(self, ctx):
        value = ctx.bench.io(self.line).get(self.line)
        ctx.measure(self.line, value, "V", low=self.min)
        if value < self.min:
            raise CheckFailed(f"{self.line} is {value}")
        return f"{value} V"

    @classmethod
    def text(cls, a):
        return f"Measure {a['line']}", f"At least {a['min']} V"
```

```toml
[project.entry-points."ecu_smoke.steps"]
lamp = "my_package.steps"
```

`ctx.measure` keeps the value for the report and for the trend over many runs. It takes `low`, `high`, and `samples`
for a curve. It does not decide the result.

The fields give the check of the test files, the form in the web editor and `docs/steps.md`. `text` gives the
report and the test specification. Raise `CheckFailed` when the ECU is wrong and `BenchError` when the
bench is.

## A device that can be lost

`probe` of a driver says whether its connection is still there, by default with `identify`. It runs after each test with an error and must
not switch anything. If it raises `BenchError`, the bench calls `close`, `connect` and `safe_state`, so these three must also work after
a connection was lost. `safe_state` has to raise `BenchError` if it could not switch off: only then does a person hear about it.

Steps and Python functions get a line with `ctx.bench.io("NAME")`. It knows the rules in `safety`. Do not take the device out of
`bench.devices` for switching: then nobody checks them, and the supervision can talk to the device at the same time.

## A power supply

Most SCPI supplies need only a profile. Copy `drivers/profiles/rigol-dp832.yaml` next to the bench file and
write its name into `profile`. What a profile can have besides the commands:

| Field | For |
|---|---|
| `identity` | A part of the answer to `*IDN?`, so that nobody controls the wrong device |
| `max_voltage` | Highest voltage of each channel |
| `setup` | Commands after connecting, such as the choice of the language |
| `select` | Command that chooses the channel, if the others do not name it: `:INST:NSEL {channel}` |
| `read_output` | Question whether the output is on. The answer is `ON` or `1` |
| `check_error`, `error_bits` | `SYST:ERR?`, or `*ESR?` with the bits that mean an error |

`toellner-toe8952.yaml` uses all of them. An address `telnet://host:port` is for devices that expect a Telnet client.

## A measuring device, a load or a generator

If it understands SCPI commands, the driver `scpi-io` needs only its commands in the bench file, see
[peripherals.md](peripherals.md).

## Another device

An `IoDevice` can have `set_pwm`, `get_pwm` and `unit` besides `set` and `get`. If its lines have a `type` such as
`digital-output`, a line of the wrong type is found before the run.

Inherit from `IoDevice`, `PowerSupply`, `Debugger` or `RemoteHost` in `ecu_smoke.drivers.base`, register it with
`@driver("name")`, and name the module in the entry points `ecu_smoke.drivers`. All steps of its kind work
with it at once.

## A checksum

All profiles of AUTOSAR are there. The project file describes others, with a formula or a Python function, see
[e2e.md](e2e.md).

## Scripts without test files

```python
from ecu_smoke import Bench

with Bench.open("bench.yaml", "project.yaml") as bench:
    bench.power_on()
    print(bench.debugger.read("DoorCtrl_State"))
    print(bench.uds.request(bytes.fromhex("22 F1 90")))
```
