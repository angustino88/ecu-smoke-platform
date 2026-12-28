"""`group` and `repeat` hold other steps. The planner opens them, see engine/plan.py."""

from typing import Any

from pydantic import Field

from ecu_smoke.engine.context import Context
from ecu_smoke.spec.types import Count, Duration
from ecu_smoke.steps.base import Step, step


@step("wait")
class Wait(Step):
    """Waits. Prefer a check with `within`, which goes on as soon as it is true."""

    time: Duration
    short = "time"

    def run(self, ctx: Context):
        ctx.sleep(self.time)

    @classmethod
    def text(cls, a):
        return f"Wait {a['time']}", ""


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
