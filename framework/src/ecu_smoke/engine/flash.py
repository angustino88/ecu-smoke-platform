"""The three ways to flash: TRACE32, a command on the bench PC, or another computer over SSH.

The files come from the software build package. `$elf` and other names of the build are filled in.
"""

from pathlib import Path
from string import Template

from ecu_smoke.drivers.command import run_command
from ecu_smoke.engine.context import Context
from ecu_smoke.errors import BenchError, NotSetUp
from ecu_smoke.spec.models import FlashProfile


def _fill(text: str, build: dict) -> str:
    try:
        return Template(text).substitute(build)
    except KeyError as error:
        raise NotSetUp(f"the build has no {error.args[0]}") from error


def flash(ctx: Context, profile: FlashProfile) -> str:
    project, build = ctx.project, ctx.build
    if profile.route == "trace32":
        arguments = [_fill(a, build) for a in profile.arguments]
        ctx.bench.debugger.run_script(project.path(str(profile.script)), arguments, profile.timeout)
        return f"{profile.script} has ended"

    if profile.route == "command":
        command = project.commands.get(str(profile.command))
        if not command:
            raise NotSetUp(f"the project has no command {profile.command}")
        code, output = run_command(
            [_fill(part, build) for part in command.run],
            profile.timeout,
            project.path(command.folder or "."),
            ctx.cancel,
        )
        ctx.log(output)
        if code not in command.exit_codes:
            raise BenchError(f"{profile.command} ended with {code}: {output.strip()[-500:]}")
        return f"exit code {code}"

    host = ctx.bench.remote(str(profile.host))
    for local, remote in profile.upload.items():
        file = Path(_fill(local, build))
        host.upload(file if file.is_absolute() else project.path(str(file)), remote)
    code, output = host.run(_fill(str(profile.command), build), profile.timeout)
    ctx.log(output)
    if code:
        raise BenchError(f"{profile.host}: exit code {code}: {output.strip()[-500:]}")
    return f"exit code {code}"
