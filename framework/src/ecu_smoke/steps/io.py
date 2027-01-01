"""The pins of the ECU, over the devices of the bench"""

from pydantic import Field, model_validator

from ecu_smoke.drivers.base import type_of
from ecu_smoke.engine.context import Context
from ecu_smoke.errors import CheckFailed
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import NumberCheck, Step, limits, step, timing


class _Line(Step):
    line: str

    def needs(self, project):
        return {f"line:{self.line}"}

    def wrong(self, bench, *good: str) -> str:
        """Not every driver gives its lines a type. Then the device says it during the run."""
        found = type_of(bench.devices, self.line)
        return f"{self.line} is a {found} on this bench" if found and found not in good else ""


@step("io.set")
class IoSet(_Line):
    """Switches a relay or a digital line, or sets an analog one, until the end of the test"""

    active: bool | None = None
    value: float | None = Field(None, description="In the unit of the line, such as V")

    @model_validator(mode="after")
    def _one(self):
        if (self.active is None) == (self.value is None):
            raise ValueError("needs either active (true or false) or value")
        return self

    def missing(self, bench):
        if self.active is False:  # each output can be released
            return self.wrong(bench, "digital-output", "analog-output", "pwm-output")
        return self.wrong(bench, "digital-output" if self.active else "analog-output")

    def run(self, ctx: Context):
        device = ctx.bench.io(self.line)
        ctx.undo(f"release {self.line}", lambda: device.set(self.line, False))
        value = self.active if self.value is None else self.value
        assert value is not None  # see _one
        device.set(self.line, value)

    @classmethod
    def text(cls, a):
        if a.get("value") is not None:
            return f"Set {a['line']} to {a['value']}", ""
        return f"{'Activate' if a.get('active') else 'Release'} {a['line']}", ""


@step("io.expect")
class IoExpect(NumberCheck, _Line):
    """Checks a digital input (0 or 1), an analog one, or the frequency of a PWM input"""

    def missing(self, bench):
        return self.wrong(bench, "digital-input", "analog-input", "pwm-input")

    def run(self, ctx: Context):
        device = ctx.bench.io(self.line)
        unit = device.unit(self.line)
        return ctx.expect_number(self, self.line, lambda: float(device.get(self.line)), unit)

    @classmethod
    def text(cls, a):
        return f"Read {a['line']}", f"{limits(a)}{timing(a)}"


@step("io.pwm")
class IoPwm(_Line):
    """Sends a PWM signal or a frequency until the end of the test, such as that of a speed sensor.
    For 0 % or 100 %, use a digital line."""

    frequency: float = Field(gt=0, description="Hz")
    duty: float = Field(50, gt=0, lt=100, description="%")

    def missing(self, bench):
        return self.wrong(bench, "pwm-output")

    def run(self, ctx: Context):
        device = ctx.bench.io(self.line)
        ctx.undo(f"release {self.line}", lambda: device.set(self.line, False))
        device.set_pwm(self.line, self.frequency, self.duty)

    @classmethod
    def text(cls, a):
        return f"Send {a['frequency']} Hz with {a.get('duty', 50)} % on {a['line']}", ""


@step("io.pwm_expect")
class IoPwmExpect(_Line):
    """Measures frequency and duty cycle. A line that stands still has 0 Hz at each level."""

    frequency: float | None = Field(None, gt=0, description="Hz")
    frequency_tolerance: float = Field(5, ge=0, description="In % of the frequency")
    duty: float | None = Field(None, gt=0, lt=100, description="%")
    duty_tolerance: float = Field(2, ge=0, description="In points: 50 with 2 is 48 % to 52 %")
    within: Duration = 0.0
    holds: Duration = 0.0

    @model_validator(mode="after")
    def _something(self):
        if self.frequency is None and self.duty is None:
            raise ValueError("needs frequency, duty or both")
        return self

    def missing(self, bench):
        return self.wrong(bench, "pwm-input")

    def _limits(self) -> tuple[tuple[float, float] | None, tuple[float, float] | None]:
        frequency = duty = None
        if self.frequency is not None:
            part = self.frequency_tolerance / 100
            frequency = self.frequency * (1 - part), self.frequency * (1 + part)
        if self.duty is not None:
            duty = self.duty - self.duty_tolerance, self.duty + self.duty_tolerance
        return frequency, duty

    def run(self, ctx: Context):
        device = ctx.bench.io(self.line)
        wanted = self._limits()
        last: tuple[float, float] | None = None

        def read() -> tuple[float, float]:
            nonlocal last
            last = device.get_pwm(self.line)
            return last

        def good(found: float, limit: tuple[float, float] | None) -> bool:
            return limit is None or limit[0] - 1e-9 <= found <= limit[1] + 1e-9

        def accepts(found: tuple[float, float]) -> bool:
            return found[0] > 0 and good(found[0], wanted[0]) and good(found[1], wanted[1])

        def show(found: tuple[float, float]) -> str:
            return f"{found[0]:.5g} Hz with {found[1]:.3g} %" if found[0] else "without any edge"

        try:
            return ctx.expect(self.line, read, accepts, self.within, self.holds, show)
        except CheckFailed as error:
            expected = self.text(self.model_dump())[1].partition(" within")[0]
            raise CheckFailed(f"{error}, expected {expected}") from error
        finally:
            if last:
                for name, unit, value, limit in zip(
                    ("frequency", "duty cycle"), ("Hz", "%"), last, wanted, strict=True
                ):
                    low, high = limit or (None, None)
                    right = value > 0 and good(value, limit)
                    ctx.measure(f"{self.line}: {name}", value, unit, low, high, good=right)

    @classmethod
    def text(cls, a):
        parts = []
        if a.get("frequency") is not None:
            parts.append(f"{a['frequency']} Hz ± {a.get('frequency_tolerance', 5)} %")
        if a.get("duty") is not None:
            parts.append(f"duty cycle {a['duty']} % ± {a.get('duty_tolerance', 2)}")
        return f"Measure the PWM signal on {a['line']}", f"{' and '.join(parts)}{timing(a)}"
