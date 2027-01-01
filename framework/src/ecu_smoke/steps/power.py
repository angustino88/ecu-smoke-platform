import time
from itertools import pairwise
from typing import Literal

from pydantic import Field, model_validator

from ecu_smoke.engine.context import Context
from ecu_smoke.errors import BenchError
from ecu_smoke.spec.models import BenchConfig
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import NumberCheck, Step, limits, step, timing


def outside(bench: BenchConfig, name: str, voltage: float) -> str:
    rail = bench.rails.get(name)
    if not rail or rail.min_voltage <= voltage <= rail.max_voltage:
        return ""
    return f"{name} of the bench goes only from {rail.min_voltage:g} to {rail.max_voltage:g} V"


PAUSE = 0.05  # s between two values. A supply needs some ms for each command.


def follow(ctx: Context, name: str, points: list[tuple[float, float]]) -> float:
    """Sets the voltage along the lines between the points, each with its time in s and V. Every
    point is sent, also if the supply is too slow for it. The result is the longest delay in s."""
    bench, rail = ctx.bench, ctx.bench.rail(name)
    off = rail.voltage * 0.4  # below it an ECU has surely lost its RAM
    ctx.undo(f"set {name} back", lambda: bench.set_voltage(name, rail.voltage))
    start, longest = time.monotonic(), 0.0
    lost, back = bench.set_voltage_of(name) < off, False
    for (begin, first), (end, last) in pairwise([(0.0, bench.set_voltage_of(name)), *points]):
        while (now := time.monotonic() - start) < end:
            part = (now - begin) / (end - begin)
            if first != last:
                bench.set_voltage(name, round(first + (last - first) * max(part, 0), 3))
            left = end - (time.monotonic() - start)
            ctx.sleep(max(min(PAUSE, left), 0))
        bench.set_voltage(name, last)
        longest = max(longest, time.monotonic() - start - end)
        if last < off:
            ctx.forget_memory()
            lost = True
        elif lost:
            ctx.powered_at = start + begin
            lost, back = False, True
    if back:
        bench.reconnect_debugger()
    return longest


class _Rails(Step):
    rails: list[str] | None = None

    def needs(self, project):
        return {f"rail:{name}" for name in self.rails} if self.rails else {"power"}

    @staticmethod
    def names(a) -> str:
        rails = a.get("rails")
        return ", ".join(rails) if isinstance(rails, list) else (rails or "all supply rails")


@step("power.on")
class PowerOn(_Rails):
    """Switches rails on with the voltage and the limits of the bench file"""

    off_time: Duration = Field(
        "200ms",
        validate_default=True,
        description="Since `power.off`, at least. An ECU keeps its RAM for a moment",
    )

    def run(self, ctx: Context):
        ctx.sleep(max(0.0, ctx.off_at + self.off_time - time.monotonic()))
        ctx.power_on(self.rails)

    @classmethod
    def text(cls, a):
        return f"Switch on {cls.names(a)}", ""


@step("power.off")
class PowerOff(_Rails):
    """Switches rails off and waits until their voltage has dropped"""

    def run(self, ctx: Context):
        ctx.power_off(self.rails)

    @classmethod
    def text(cls, a):
        return f"Switch off {cls.names(a)}", ""


@step("power.cycle")
class PowerCycle(_Rails):
    """Off and on again. The debugger connects again afterwards."""

    off_time: Duration = 0.2

    def run(self, ctx: Context):
        ctx.power_off(self.rails)
        ctx.sleep(self.off_time)
        ctx.power_on(self.rails)

    @classmethod
    def text(cls, a):
        return f"Switch {cls.names(a)} off and on again", ""


@step("power.set")
class PowerSet(Step):
    """Changes the voltage of a rail, within its limits in the bench file. The end of the test sets
    it back."""

    rail: str
    voltage: float

    def needs(self, project):
        return {f"rail:{self.rail}"}

    def missing(self, bench):
        return outside(bench, self.rail, self.voltage)

    def run(self, ctx: Context):
        normal = ctx.bench.rail(self.rail).voltage
        ctx.undo(f"set {self.rail} back", lambda: ctx.bench.set_voltage(self.rail, normal))
        ctx.bench.set_voltage(self.rail, self.voltage)

    @classmethod
    def text(cls, a):
        return f"Set {a['rail']} to {a['voltage']} V", ""


@step("power.ramp")
class PowerRamp(Step):
    """Changes the voltage of a rail slowly, as a battery that gets weak or a start of the engine.
    The end of the test sets it back."""

    rail: str
    to: float | None = Field(
        None, description="V, within the limits of the bench file. Empty: its normal voltage"
    )
    time: Duration = Field(description="For the whole way")
    slow = True

    def needs(self, project):
        return {f"rail:{self.rail}"}

    def missing(self, bench):
        return "" if self.to is None else outside(bench, self.rail, self.to)

    def run(self, ctx: Context):
        to = ctx.bench.rail(self.rail).voltage if self.to is None else self.to
        first, start = ctx.bench.set_voltage_of(self.rail), time.monotonic()
        follow(ctx, self.rail, [(self.time, to)])
        return f"from {first:g} V to {to:g} V in {time.monotonic() - start:.1f} s"

    @classmethod
    def text(cls, a):
        to = "its normal voltage" if a.get("to") is None else f"{a['to']} V"
        return f"Change {a['rail']} slowly to {to}, in {a['time']}", ""


@step("power.profile")
class PowerProfile(Step):
    """Changes the voltage of a rail along several points, such as the start of an engine. Between
    two points it follows a line. Two points at the same time are a jump. A bench supply needs some
    10 ms for each value, so shorter pulses need a generator. The end of the test sets it back."""

    rail: str
    points: list[tuple[Duration, float]] = Field(
        min_length=2,
        description="Time since the start, and V within the limits of the bench file",
        examples=[[["0s", 13.5], ["100ms", 6.5], ["1s", 6.5], ["1.5s", 13.5]]],
    )
    max_delay: Duration = Field(
        "100ms",
        validate_default=True,
        description="How late a point may come. More is an error of the bench",
    )
    slow = True

    @model_validator(mode="after")
    def _order(self):
        times = [time for time, _ in self.points]
        if times[0] or times != sorted(times):
            raise ValueError("the points must start at 0s and be in the order of their time")
        return self

    def needs(self, project):
        return {f"rail:{self.rail}"}

    def missing(self, bench):
        return next(filter(None, (outside(bench, self.rail, v) for _, v in self.points)), "")

    def run(self, ctx: Context):
        late = follow(ctx, self.rail, self.points)
        ctx.measure("latest point", late * 1000, "ms", high=self.max_delay * 1000)
        if late > self.max_delay:
            raise BenchError(
                f"the supply was up to {late * 1000:.0f} ms late, at most "
                f"{self.max_delay * 1000:.0f} ms are allowed, so the ECU has seen another profile"
            )
        lowest = min(voltage for _, voltage in self.points)
        return f"down to {lowest:g} V, at most {late * 1000:.0f} ms late"

    @classmethod
    def text(cls, a):
        points = a["points"]
        if isinstance(points, list):
            points = ", ".join(f"{v} V at {t}" for t, v in points)
        return f"Change {a['rail']} along {points}", ""


@step("power.expect")
class PowerExpect(NumberCheck):
    """Checks the voltage or the current of a rail"""

    rail: str
    quantity: Literal["voltage", "current"]

    def needs(self, project):
        return {f"rail:{self.rail}"}

    def run(self, ctx: Context):
        place, unit = (0, "V") if self.quantity == "voltage" else (1, "A")
        return ctx.expect_number(
            self,
            f"{self.quantity} of {self.rail}",
            lambda: ctx.bench.measure(self.rail)[place],
            unit,
        )

    @classmethod
    def text(cls, a):
        unit = "V" if a["quantity"] == "voltage" else "A"
        return f"Measure the {a['quantity']} of {a['rail']}", f"{limits(a)} {unit}{timing(a)}"
