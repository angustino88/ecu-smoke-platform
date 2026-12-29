from string import Template
from typing import Any

from pydantic import Field

from ecu_smoke.drivers.command import run_command
from ecu_smoke.engine.context import Context
from ecu_smoke.engine.flash import flash
from ecu_smoke.errors import BenchError, SpecError
from ecu_smoke.spec.functions import check_arguments, load_function
from ecu_smoke.spec.types import Duration
from ecu_smoke.steps.base import Step, step


@step("cmd.run")
class CmdRun(Step):
    """Runs a named command of the project on the bench PC. Tests cannot run any other command."""

    command: str
    inputs: dict[str, str] = Field({}, description="For $name in the command")
    contains: str | None = Field(None, description="Text that the output must have")
    short = "command"
    slow = True

    def check(self, project, databases):
        if self.command not in project.commands:
            raise SpecError(f"the project has no command {self.command}")
        self._arguments(project)

    def _arguments(self, project) -> list[str]:
        try:
            run = project.commands[self.command].run
            return [Template(part).substitute(self.inputs) for part in run]
        except KeyError as error:
            raise SpecError(f"command {self.command} needs the input {error}") from error

    def run(self, ctx: Context):
        config = ctx.project.commands[self.command]
        folder = ctx.project.path(config.folder or ".")
        code, output = run_command(self._arguments(ctx.project), config.timeout, folder, ctx.cancel)
        ctx.log(output)
        if code not in config.exit_codes:
            raise BenchError(f"{self.command} ended with {code}: {output.strip()[-500:]}")
        if self.contains and self.contains not in output:
            raise BenchError(f"{self.command}: the output has no {self.contains!r}")
        return f"exit code {code}"

    @classmethod
    def text(cls, a):
        return f"Run the command `{a['command']}`", "It ends without an error"


@step("python.run")
class PythonRun(Step):
    """Calls a Python function of the project or of a layer, for what no other step can do. Write a
    block around it, so that tests use a name and not a file."""

    function: str = Field(examples=["python/lin.py:wake"])
    arguments: dict[str, Any] = {}
    title: str = Field("", description="What it does, for the report")
    short = "function"
    slow = True

    def check(self, project, databases):
        check_arguments(self.function, project.reviewed, set(self.arguments))

    def run(self, ctx: Context):
        found = load_function(self.function, ctx.project.reviewed)(ctx, **self.arguments)
        return None if found is None else str(found)

    @classmethod
    def text(cls, a):
        return a.get("title") or f"Call `{a['function']}`", "It ends without an error"


@step("remote.run")
class RemoteRun(Step):
    """Runs a command on another computer over SSH"""

    host: str
    command: str
    timeout: Duration = 60.0
    contains: str | None = None
    slow = True

    def needs(self, project):
        return {f"remote:{self.host}"}

    def run(self, ctx: Context):
        code, output = ctx.bench.remote(self.host).run(self.command, self.timeout)
        ctx.log(output)
        if code:
            raise BenchError(f"{self.host}: exit code {code}: {output.strip()[-500:]}")
        if self.contains and self.contains not in output:
            raise BenchError(f"{self.host}: the output has no {self.contains!r}")
        return f"exit code {code}"

    @classmethod
    def text(cls, a):
        return f"Run `{a['command']}` on {a['host']}", "It ends without an error"


@step("flash.run")
class FlashRun(Step):
    """Flashes the build with a profile of the project"""

    profile: str
    short = "profile"
    slow = True

    def needs(self, project):
        profile = project.flash.get(self.profile)
        if profile and profile.route == "trace32":
            return {"debugger"}
        return {f"remote:{profile.host}"} if profile and profile.route == "ssh" else set()

    def check(self, project, databases):
        if self.profile not in project.flash:
            raise SpecError(f"the project has no flash profile {self.profile}")

    def run(self, ctx: Context):
        return flash(ctx, ctx.project.flash[self.profile])

    @classmethod
    def text(cls, a):
        return f"Flash the build with `{a['profile']}`", "It ends without an error"
