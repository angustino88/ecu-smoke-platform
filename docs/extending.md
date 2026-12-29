# Add steps, drivers and libraries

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

## A power supply

Most SCPI supplies need only a profile. Copy `drivers/profiles/rigol-dp832.yaml` next to the bench file and
write its name into `profile`.

## Another device

Inherit from `IoDevice`, `PowerSupply`, `Debugger` or `RemoteHost` in `ecu_smoke.drivers.base`, register it with
`@driver("name")`, and name the module in the entry points `ecu_smoke.drivers`. All steps of its kind work
with it at once.

## A checksum

```python
from ecu_smoke.can.protection import PROFILES, Profile

PROFILES["my-profile"] = Profile(checksum=lambda data_id, data: ..., counter_max=15)
```

## Scripts without test files

```python
from ecu_smoke import Bench

with Bench.open("bench.yaml", "project.yaml") as bench:
    bench.power_on()
    print(bench.debugger.read("DoorCtrl_State"))
    print(bench.uds.request(bytes.fromhex("22 F1 90")))
```
