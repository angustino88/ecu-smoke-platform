"""What a customer team or a project team has decided about a test that it did not write."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import chain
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


def _exactness(choice: str) -> tuple:
    """Higher if it names the test more exactly. The text itself is last, so that two entries never
    depend on their order in a file, which the web page does not keep."""
    name, _, row = choice.partition("[")
    return "*" not in name, bool(row), "*" not in row, len(choice.replace("*", "")), choice


def adjusted(test: TestCase, project: Project, team: str = "", row: str = "") -> Adjusted:
    """If several entries say something else, the layer above counts, and in one layer the entry
    that names the test more exactly. `team`: who keeps the layer, for a test without an owner."""
    result = Adjusted(test)
    changed: dict[str, Any] = {"owner": test.owner or team}
    layers = {layer.key: number for number, layer in enumerate(project.stack)}
    entries = {c: given for c, given in project.adjust.items() if chosen(c, test.id, row)}

    def ordered(part: str, choices: Iterable[str], name: str = "") -> list[str]:
        """The last one counts"""

        def place(choice: str) -> tuple:
            who = project.origin_of(".".join(filter(None, [part, choice, name])))
            return layers.get(who, len(layers)), _exactness(choice)

        return sorted(choices, key=place)

    for name in ("level", "timeout", "owner"):
        for choice in ordered("adjust", entries, name):
            if (value := getattr(entries[choice], name)) is not None:
                changed[name] = value
    for name in ("setup", "teardown"):
        more = [getattr(entries[c], name) for c in ordered("adjust", entries, name)]
        changed[name] = [*getattr(test, name), *chain.from_iterable(more)]
    for name in dict.fromkeys(name for given in entries.values() for name in given.values):
        place = f"values.{name}"
        givers = [c for c in entries if name in entries[c].values]
        choice = ordered("adjust", givers, place)[-1]
        result.values[name] = entries[choice].values[name]
        result.givers[name] = project.origin_of(f"adjust.{choice}.{place}")
    reasons = [
        (layers.get(who, len(layers)), _exactness(choice), f"{who}: {said['reason']}")
        for choice in entries
        for who, said in said_by(project, "adjust", choice)
        if isinstance(said, dict) and said.get("reason")
    ]
    result.reasons = [text for *_, text in sorted(reasons)]
    more_ids = [r for c, ids in project.references.items() if chosen(c, test.id, row) for r in ids]
    changed["references"] = list(dict.fromkeys([*test.references, *more_ids]))
    result.test = test.model_copy(update=changed)
    if off := ordered("skip", [c for c in project.skip if chosen(c, test.id, row)]):
        result.skip = project.skip[off[-1]]
    return result
