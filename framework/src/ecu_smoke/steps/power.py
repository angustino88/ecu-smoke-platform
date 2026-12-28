from typing import Literal

from ecu_smoke.engine.context import Context
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import NumberCheck, Step, limits, step, timing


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

    def run(self, ctx: Context):
        normal = ctx.bench.rail(self.rail).voltage
        ctx.undo(f"set {self.rail} back", lambda: ctx.bench.set_voltage(self.rail, normal))
        ctx.bench.set_voltage(self.rail, self.voltage)

    @classmethod
    def text(cls, a):
        return f"Set {a['rail']} to {a['voltage']} V", ""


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
