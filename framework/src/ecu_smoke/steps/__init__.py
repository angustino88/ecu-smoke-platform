"""All steps that a test can use. See base.py for how to add one."""

from functools import cache
from importlib import import_module
from importlib.metadata import entry_points

from ecu_smoke.steps.base import REGISTRY, Step, step

_OWN = ["power", "can", "uds", "t32", "io", "tools", "flow"]


@cache
def steps() -> dict[str, type[Step]]:
    """Name and class. The first call also loads the steps of other packages."""
    for module in _OWN:
        import_module(f"ecu_smoke.steps.{module}")
    for entry in entry_points(group="ecu_smoke.steps"):
        entry.load()
    return REGISTRY


__all__ = ["Step", "step", "steps"]
