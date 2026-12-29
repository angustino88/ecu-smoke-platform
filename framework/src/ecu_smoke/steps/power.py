import time
from typing import ClassVar, Literal

from pydantic import Field

from ecu_smoke.engine.context import Context
from ecu_smoke.spec.models import BenchConfig
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import NumberCheck, Step, limits, step, timing


def outside(bench: BenchConfig, name: str, voltage: float) -> str:
    rail = bench.rails.get(name)
    if not rail or rail.min_voltage <= voltage <= rail.max_voltage:
        return ""
    return f"{name} of the bench goes only from {rail.min_voltage:g} to {rail.max_voltage:g} V"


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

    def run(self, ctx: Context):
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
    PAUSE: ClassVar[float] = 0.05  # between two values. A supply needs some ms for each command.

    def needs(self, project):
        return {f"rail:{self.rail}"}

    def missing(self, bench):
        return "" if self.to is None else outside(bench, self.rail, self.to)

    def run(self, ctx: Context):
        bench, rail = ctx.bench, ctx.bench.rail(self.rail)
        to = rail.voltage if self.to is None else self.to
        first, start = bench.set_voltage_of(self.rail), time.monotonic()
        off = rail.voltage * 0.4  # below it an ECU has surely lost its RAM
        ctx.undo(f"set {self.rail} back", lambda: bench.set_voltage(self.rail, rail.voltage))
        while (part := (time.monotonic() - start) / max(self.time, 1e-9)) < 1:
            bench.set_voltage(self.rail, round(first + (to - first) * part, 3))
            ctx.sleep(self.PAUSE)
        bench.set_voltage(self.rail, to)
        if to < off:
            ctx.forget_memory()
        elif first < off:
            ctx.powered_at = start
            bench.reconnect_debugger()
        return f"from {first:g} V to {to:g} V in {time.monotonic() - start:.1f} s"

    @classmethod
    def text(cls, a):
        to = "its normal voltage" if a.get("to") is None else f"{a['to']} V"
        return f"Change {a['rail']} slowly to {to}, in {a['time']}", ""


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
