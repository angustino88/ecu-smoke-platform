"""What a customer team or a project team has decided about a test that it did not write."""

import re
from dataclasses import dataclass, field
from typing import Any

from ecu_smoke.spec.models import Project, TestCase


@dataclass
class Adjusted:
    test: TestCase
    values: dict[str, Any] = field(default_factory=dict)  # only for this test
    givers: dict[str, str] = field(default_factory=dict)  # layer of each of these values
    reasons: list[str] = field(default_factory=list)  # with the layer that has decided
    skip: str = ""  # why it does not run


def chosen(choice: str, test: str, row: str = "") -> bool:
    """`COM-*`, `FM-002` or `FM-002[LampOpen]`. One without a row is about all of them."""
    name, _, wanted = choice.partition("[")
    return _star(name, test) and (not wanted or _star(wanted.removesuffix("]"), row))


def _star(pattern: str, text: str) -> bool:
    return bool(re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), text))


def adjusted(test: TestCase, project: Project, team: str = "", row: str = "") -> Adjusted:
    """`team`: who keeps the layer of the test, for a test without an own owner"""
    result = Adjusted(test)
    changed: dict[str, Any] = {"owner": test.owner or team}
    for choice, given in project.adjust.items():
        if not chosen(choice, test.id, row):
            continue
        for name in ("level", "timeout", "owner"):
            if (value := getattr(given, name)) is not None:
                changed[name] = value
        for name in ("setup", "teardown"):
            changed[name] = changed.get(name, getattr(test, name)) + getattr(given, name)
        result.values |= given.values
        place = f"adjust.{choice}"
        result.givers |= {
            name: project.origin_of(f"{place}.values.{name}") for name in given.values
        }
        who = project.origin_of(f"{place}.reason")
        result.reasons.append(f"{who}: {given.reason}")
    more = [r for c, found in project.references.items() if chosen(c, test.id, row) for r in found]
    changed["references"] = list(dict.fromkeys([*test.references, *more]))
    result.test = test.model_copy(update=changed)
    result.skip = next((why for c, why in project.skip.items() if chosen(c, test.id, row)), "")
    return result
