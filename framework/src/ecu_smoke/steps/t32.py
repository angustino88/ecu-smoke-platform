from fnmatch import fnmatchcase
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ecu_smoke.engine.context import Context
from ecu_smoke.engine.measure import Curve
from ecu_smoke.errors import BenchError, CheckFailed, SpecError
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import NumberCheck, Step, limits, show, step, timing


class _Debugger(Step):
    def needs(self, project):
        return {"debugger"}


@step("t32.read")
class T32Read(_Debugger):
    """Reads a variable of the ECU software and keeps its value"""

    variable: str
    save: str

    def run(self, ctx: Context):
        value = ctx.saved[self.save] = ctx.bench.debugger.read(self.variable)
        return show(value)

    @classmethod
    def text(cls, a):
        return f"Read {a['variable']} and keep the value as `{a['save']}`", ""


@step("t32.write")
class T32Write(_Debugger):
    """Writes a variable. Use one that the software only reads, such as a test override."""

    variable: str
    value: float
    restore: bool = True

    def check(self, project, databases):
        if not any(fnmatchcase(self.variable, name) for name in project.writable.variables):
            raise SpecError(f"{self.variable} is not in `writable: variables` of the project")

    def run(self, ctx: Context):
        debugger, value = ctx.bench.debugger, self.value
        if self.restore:
            before = debugger.read(self.variable)
            ctx.undo(
                f"write {self.variable} back",
                lambda: debugger.write(self.variable, before),
                memory=True,
            )
        debugger.write(self.variable, int(value) if value.is_integer() else value)

    @classmethod
    def text(cls, a):
        return f"Write {a['variable']} = {a['value']}", ""


@step("t32.expect")
class T32Expect(NumberCheck):
    """Checks a variable of the ECU software"""

    variable: str

    def needs(self, project):
        return {"debugger"}

    def run(self, ctx: Context):
        return ctx.expect_number(
            self, self.variable, lambda: ctx.bench.debugger.read(self.variable)
        )

    @classmethod
    def text(cls, a):
        return f"Read {a['variable']}", f"{limits(a)}{timing(a)}"


@step("t32.record")
class T32Record(_Debugger):
    """Records variables while the next steps run, also values that are there only for a moment"""

    variables: list[str] = Field(min_length=1, max_length=16)
    period: Annotated[Duration, Field(ge=0.005, le=1)] = Field(
        "10ms",
        validate_default=True,
        description="From 5ms to 1s. TRACE32 can be slower, with many variables or a slow CPU",
    )

    @model_validator(mode="after")
    def _once(self):
        if len(set(self.variables)) < len(self.variables):
            raise ValueError("each variable only once")
        return self

    def run(self, ctx: Context):
        debugger = ctx.bench.debugger
        ctx.recorded = {}
        ctx.undo("stop the recording", lambda: debugger.stop_recording(keep=False))
        debugger.start_recording(self.variables, self.period)

    @classmethod
    def text(cls, a):
        names = a["variables"]
        what = ", ".join(names) if isinstance(names, list) else names
        return f"Record {what} every {a.get('period', '10ms')}", ""


@step("t32.recorded")
class T32Recorded(_Debugger):
    """Ends the recording and checks every value of a variable in it"""

    variable: str
    min: float | None = Field(None, description="No value may be lower")
    max: float | None = Field(None, description="No value may be higher")
    reaches: float | None = Field(None, description="This value must be there at least once")
    tolerance: float = Field(0.0, ge=0, description="Of `reaches`")

    @model_validator(mode="after")
    def _something(self):
        if self.min is None and self.max is None and self.reaches is None:
            raise ValueError("needs min, max or reaches")
        return self

    def run(self, ctx: Context):
        ctx.recorded = ctx.recorded or ctx.bench.debugger.stop_recording()
        if self.variable not in ctx.recorded:
            there = ", ".join(ctx.recorded) or "nothing"
            raise SpecError(f"{self.variable} was not recorded, but {there}")
        samples = ctx.recorded[self.variable]
        low, high = min(v for _, v in samples), max(v for _, v in samples)
        wrong = next(
            (
                (time, value)
                for time, value in samples
                if not (self.min is None or value >= self.min)  # also what is not a number
                or not (self.max is None or value <= self.max)
            ),
            None,
        )
        margin = max(self.tolerance, 1e-9)
        reached = self.reaches is None or any(abs(v - self.reaches) <= margin for _, v in samples)

        curve = Curve()
        for time, value in samples:
            curve.add(time, value)
        name, good = f"{self.variable}, recorded", wrong is None and reached
        # For the trend: the lowest value if only that has a limit, else the highest
        shown = low if self.max is None and self.min is not None else high
        ctx.measure(name, shown, "", self.min, self.max, curve.points, good)
        if wrong:
            raise CheckFailed(
                f"{self.variable} is {show(wrong[1])} after {wrong[0] * 1000:.0f} ms of the "
                f"recording, expected {self.wanted(self.model_dump())}"
            )
        if not reached:
            raise CheckFailed(
                f"{self.variable} is never {show(self.reaches)}, only {show(low)} to {show(high)}"
            )
        gap = max((b[0] - a[0] for a, b in zip(samples, samples[1:], strict=False)), default=0)
        return (
            f"{show(low)} to {show(high)} in {len(samples)} values, "
            f"at most {gap * 1000:.0f} ms apart"
        )

    @staticmethod
    def wanted(a) -> str:
        parts = [limits({"min": a.get("min"), "max": a.get("max")})]
        if a.get("reaches") is not None:
            tolerance = f" ± {a['tolerance']}" if a.get("tolerance") else ""
            parts.append(f"{show(a['reaches'])}{tolerance} at least once")
        return ", ".join(part for part in parts if part)

    @classmethod
    def text(cls, a):
        return f"Look at all recorded values of {a['variable']}", cls.wanted(a)


@step("t32.cpu")
class T32Cpu(_Debugger):
    """Starts or stops the CPU, or checks that it runs"""

    action: Literal["go", "halt", "expect_running"]
    short = "action"

    def run(self, ctx: Context):
        debugger = ctx.bench.debugger
        if self.action == "go":
            debugger.go()
        elif self.action == "halt":
            ctx.undo("start the CPU", debugger.go, memory=True)
            debugger.halt()
        elif not debugger.is_running():
            raise BenchError("the CPU stands still, for example at a breakpoint")

    @classmethod
    def text(cls, a):
        words = {"go": ("Start the CPU", ""), "halt": ("Stop the CPU", "")}
        return words.get(a["action"], ("Check the CPU", "It runs"))


@step("t32.script")
class T32Script(_Debugger):
    """Runs a PRACTICE script of the project or of one of its layers"""

    script: str
    arguments: list[str] = []
    timeout: Duration = 60.0
    slow = True

    def check(self, project, databases):
        self._file(project)

    def _file(self, project) -> Path:
        if not (found := project.reviewed(self.script)):
            raise SpecError(f"there is no script {self.script} in the folder of the project")
        return found

    def run(self, ctx: Context):
        script = self._file(ctx.project)
        ctx.bench.debugger.run_script(script, self.arguments, self.timeout)

    @classmethod
    def text(cls, a):
        return f"Run the TRACE32 script {a['script']}", "It ends without an error"
