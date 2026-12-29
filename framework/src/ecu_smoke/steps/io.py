from pydantic import model_validator

from ecu_smoke.engine.context import Context
from ecu_smoke.steps.base import NumberCheck, Step, limits, step, timing


@step("io.set")
class IoSet(Step):
    """Switches a relay or a digital line, or sets an analog one, until the end of the test"""

    line: str
    active: bool | None = None
    value: float | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.active is None) == (self.value is None):
            raise ValueError("needs either active (true or false) or value")
        return self

    def needs(self, project):
        return {f"line:{self.line}"}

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
class IoExpect(NumberCheck):
    """Checks a digital (0 or 1) or an analog input"""

    line: str

    def needs(self, project):
        return {f"line:{self.line}"}

    def run(self, ctx: Context):
        device = ctx.bench.io(self.line)
        return ctx.expect_number(self, self.line, lambda: float(device.get(self.line)))

    @classmethod
    def text(cls, a):
        return f"Read {a['line']}", f"{limits(a)}{timing(a)}"
