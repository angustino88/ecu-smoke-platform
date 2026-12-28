from fnmatch import fnmatchcase
from typing import Literal

from ecu_smoke.engine.context import Context
from ecu_smoke.errors import BenchError, SpecError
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
    """Runs a PRACTICE script of the project"""

    script: str
    arguments: list[str] = []
    timeout: Duration = 60.0
    slow = True

    def check(self, project, databases):
        path = project.path(self.script).resolve()
        if not (path.is_relative_to(project.folder.resolve()) and path.is_file()):
            raise SpecError(f"there is no script {self.script} in the folder of the project")

    def run(self, ctx: Context):
        script = ctx.project.path(self.script)
        ctx.bench.debugger.run_script(script, self.arguments, self.timeout)

    @classmethod
    def text(cls, a):
        return f"Run the TRACE32 script {a['script']}", "It ends without an error"
