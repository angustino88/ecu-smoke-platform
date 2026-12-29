"""A step is the smallest action of a test. To add one, write a class:

    @step("lamp.expect")
    class LampExpect(Step):
        '''Checks the brightness of a lamp'''

        lamp: str
        min: float

        def run(self, ctx):
            measured = ...
            if measured < self.min:
                raise CheckFailed(f"{self.lamp}: {measured}")
            return f"{measured} lx"  # shown in the report

        @classmethod
        def text(cls, a):
            return f"Measure lamp {a['lamp']}", f"At least {a['min']} lx"

Its fields are also the form in the web editor and the check of the test file.
"""

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, model_validator

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.types import Duration

if TYPE_CHECKING:
    from ecu_smoke.can.database import Database
    from ecu_smoke.engine.context import Context
    from ecu_smoke.spec.models import BenchConfig, Project

REGISTRY: dict[str, type[Step]] = {}


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: ClassVar[str]
    short: ClassVar[str | None] = None  # field for the short form: `wait: 500ms`
    slow: ClassVar[bool] = False  # can take minutes, so its start is reported too

    def needs(self, project: Project) -> set[str]:
        """What the bench must have: debugger, uds, rail:KL30, line:WAKEUP, bus:body, remote:host"""
        return set()

    def check(self, project: Project, databases: dict[str, Database]) -> None:
        """Raises SpecError for what can be seen before the run"""

    def missing(self, bench: BenchConfig) -> str:
        """Why this bench cannot do it, for what `needs` cannot say. Empty: it can"""
        return ""

    def run(self, ctx: Context) -> str | None:
        """Raises CheckFailed or BenchError. The returned text says what was measured."""
        raise NotImplementedError

    @classmethod
    def text(cls, a: dict[str, Any]) -> tuple[str, str]:
        """What to do and what is expected, for people. `a` holds the values as they are written,
        so they can still be placeholders."""
        return cls.name, ""


def step[T: type[Step]](name: str) -> Callable[[T], T]:
    def register(cls: T) -> T:
        if REGISTRY.get(name, cls).__qualname__ != cls.__qualname__:
            raise SpecError(f"there are two steps with the name {name}")
        cls.name = name
        REGISTRY[name] = cls
        return cls

    return register


class NumberCheck(Step):
    """Fields of every step that compares a number"""

    equals: float | None = None
    tolerance: float = 0.0
    min: float | None = None
    max: float | None = None
    within: Duration = 0.0
    holds: Duration = 0.0

    @model_validator(mode="after")
    def _something(self):
        if self.equals is None and self.min is None and self.max is None:
            raise ValueError("needs equals, min or max")
        return self

    def accepts(self, value: float) -> bool:
        if self.equals is not None and not math.isclose(
            value, self.equals, rel_tol=1e-6, abs_tol=max(self.tolerance, 1e-9)
        ):
            return False
        return (self.min is None or value >= self.min) and (self.max is None or value <= self.max)

    def limits(self) -> tuple[float | None, float | None]:
        """The lowest and the highest good value"""
        low, high = self.min, self.max
        if self.equals is not None:
            low = max(self.equals - self.tolerance, low if low is not None else -math.inf)
            high = min(self.equals + self.tolerance, high if high is not None else math.inf)
        return low, high

    def wanted(self) -> str:
        return limits(self.model_dump())


def limits(a: dict[str, Any]) -> str:
    parts = []
    if a.get("equals") is not None:
        tolerance = f" ± {a['tolerance']}" if a.get("tolerance") else ""
        parts.append(f"{show(a['equals'])}{tolerance}")
    if a.get("min") is not None:
        parts.append(f"at least {show(a['min'])}")
    if a.get("max") is not None:
        parts.append(f"at most {show(a['max'])}")
    return " and ".join(parts)


def timing(a: dict[str, Any]) -> str:
    text = f" within {a['within']}" if a.get("within") else ""
    return text + (f", for {a['holds']}" if a.get("holds") else "")


def show(value: Any) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


def hexa(value: Any, digits: int) -> str:
    """0x0101, or the text of a placeholder"""
    return f"0x{value:0{digits}X}" if isinstance(value, int) else str(value)
