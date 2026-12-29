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


def said_by(project: Project, part: str, name: str) -> list[tuple[str, Any]]:
    """What each layer has given, from the lowest one up. The last one counts, and the reasons of
    the others stay visible, because a part of what they have decided can still count."""
    # The web replaces a part of the project file as a whole, so one origin tells it for all of it
    web = any(
        who == "web" and f"{place}.".startswith(f"{part}.") for place, who in project.origin.items()
    )
    own = "web" if web else "project"
    given = [*((layer.key, layer.defaults) for layer in project.stack), (own, project.own)]
    found = []
    for who, data in given:
        content = data.get(part)
        if isinstance(content, dict) and name in content:
            found.append((who, content[name]))
    return found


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
        for who, said in said_by(project, "adjust", choice):
            if isinstance(said, dict) and said.get("reason"):
                result.reasons.append(f"{who}: {said['reason']}")
    more = [r for c, found in project.references.items() if chosen(c, test.id, row) for r in found]
    changed["references"] = list(dict.fromkeys([*test.references, *more]))
    result.test = test.model_copy(update=changed)
    result.skip = next((why for c, why in project.skip.items() if chosen(c, test.id, row)), "")
    return result
