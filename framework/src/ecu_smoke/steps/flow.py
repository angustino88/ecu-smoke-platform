"""`group`, `repeat` and `each` hold other steps. The planner opens them, see engine/plan.py."""

from typing import Any, Literal

from pydantic import Field

from ecu_smoke.engine.context import Context
from ecu_smoke.errors import CheckFailed
from ecu_smoke.spec.types import Count, Duration
from ecu_smoke.steps.base import Step, step


@step("wait")
class Wait(Step):
    """Waits. Prefer a check with `within`, which goes on as soon as it is true."""

    time: Duration
    short = "time"
    slow = True

    def run(self, ctx: Context):
        ctx.sleep(self.time)

    @classmethod
    def text(cls, a):
        return f"Wait {a['time']}", ""


@step("user.confirm")
class UserConfirm(Step):
    """Asks a person, for example to connect a cable, and waits for Yes or No"""

    message: str = Field(min_length=1, max_length=500)
    timeout: Duration = 1800.0
    short = "message"
    slow = True

    def run(self, ctx: Context):
        yes, who = ctx.ask(self.message, self.timeout)
        if not yes:
            raise CheckFailed(f"{who} answered No")
        return f"{who} answered Yes"

    @classmethod
    def text(cls, a):
        return f"Ask a person: {a['message']}", "The answer is Yes"


@step("suite.run")
class SuiteRun(Step):
    """Runs the tests of the platform and of the project. Only for the stages of a pipeline"""

    level: Literal["smoke", "full"] = "smoke"
    only: list[str] = Field([], description="Components, test IDs or `tag:name`. Empty: all")
    short = "level"

    @classmethod
    def text(cls, a):
        only = a.get("only")
        chosen = ", ".join(only) if isinstance(only, list) else only
        return f"Run the {a.get('level', 'smoke')} tests" + (f": {chosen}" if chosen else ""), ""


@step("group")
class Group(Step):
    """Steps with a common title"""

    title: str
    steps: list[dict[str, Any]] = Field(min_length=1)

    @classmethod
    def text(cls, a):
        return a["title"], ""


@step("repeat")
class Repeat(Step):
    """Steps that run several times"""

    times: Count
    steps: list[dict[str, Any]] = Field(min_length=1)

    @classmethod
    def text(cls, a):
        return f"Repeat {a['times']} times", ""


@step("each")
class Each(Step):
    """Steps that run once for each entry of a list, such as several values of one signal. They use
    its fields as `${item.value}`"""

    of: list[dict[str, Any]] = Field(
        min_length=1, description="The entries, or a list of the project such as `${row.values}`"
    )
    title: str = Field("", description="Of each time, such as `${item.value} km/h`")
    steps: list[dict[str, Any]] = Field(min_length=1)

    @classmethod
    def text(cls, a):
        of = a["of"]
        if isinstance(of, str):
            return f"For each entry of {of}", ""
        return f"For each of {len(of)} {'entry' if len(of) == 1 else 'entries'}", ""
