"""Which project data a test uses, read from its steps. So the documents and the page can never name
data that a test does not need, or forget some."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Any

from ecu_smoke.spec.adjust import chosen
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.models import Project, TestCase
from ecu_smoke.spec.variables import references

OTHERS = ("saved", "input", "var", "item")  # known without the project


@dataclass
class Uses:
    values: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)  # of the row of `for_each`
    build: list[str] = field(default_factory=list)


def _names(tests: TestSet, value: Any, seen: tuple[str, ...] = ()) -> Iterator[str]:
    yield from sorted(references(value))
    if isinstance(value, dict):
        if "use" in value:
            args = value["use"]
            name = args.get("block") if isinstance(args, dict) else args
            if name in tests.blocks and name not in seen:
                block = tests.blocks[name]
                yield from _names(tests, [block.inputs, *block.steps], (*seen, str(name)))
        for inner in value.values():
            yield from _names(tests, inner, seen)
    elif isinstance(value, list):
        for inner in value:
            yield from _names(tests, inner, seen)


def uses(tests: TestSet, test: TestCase, before: bool = True) -> Uses:
    """`before`: also what the common start needs"""
    first = tests.before.get(test.id, []) if before else []
    found = Uses()
    steps = [*first, *test.setup, *test.steps, *test.teardown]
    for name in dict.fromkeys(_names(tests, steps)):
        kind, _, rest = name.partition(".")
        if kind in ("row", "build"):
            place = found.fields if kind == "row" else found.build
            place.append(rest.partition(".")[0])
        elif kind not in OTHERS:
            found.values.append(kind)
    found.values = list(dict.fromkeys(found.values))
    found.fields = [name for name in dict.fromkeys(found.fields) if name != "name"]
    return found


def hints(tests: TestSet, project: Project) -> list[str]:
    """What is allowed, but looks like a mistake"""
    found, used, lists = [], set(tests.parameters), {t.for_each for t in tests.tests.values()}
    for test in tests.tests.values():
        used |= set(uses(tests, test).values)
    data = [project.values, project.lists, [a.setup + a.teardown for a in project.adjust.values()]]
    used |= {name.partition(".")[0] for name in references(_plain(data))}
    for place, given, known in (
        ("values", project.values, used),
        ("lists", project.lists, {name for name in lists if name} | set(tests.lists)),
    ):
        for name in given:
            if name not in known:
                near = get_close_matches(name, known, 1)
                text = f". Did you mean {near[0]}?" if near else ""
                found.append(f"{place}.{name}: no test uses it{text}")
    for choice, adjustment in project.adjust.items():
        mine = [t for t in tests.tests.values() if chosen(choice.partition("[")[0], t.id)]
        known = {name for t in mine for name in uses(tests, t).values}
        for name in adjustment.values:
            if name not in known:
                found.append(f"adjust.{choice}: the test does not use the value {name}")
    for part in ("skip", "adjust", "references"):
        found += [
            f"{part}.{choice}: no row has this name"
            for choice in getattr(project, part)
            if "[" in choice and not _row_exists(tests, project, choice)
        ]
    return found


def _plain(value: Any) -> Any:
    """Models as plain data, where placeholders can be found"""
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return [_plain(v) for v in value] if isinstance(value, list) else value


def _row_exists(tests: TestSet, project: Project, choice: str) -> bool:
    name = choice.partition("[")[0]
    for test in tests.tests.values():
        if chosen(name, test.id) and test.for_each:
            rows = project.lists.get(test.for_each)
            if not isinstance(rows, list):
                return True  # from the database of a bus, or not set up
            if any(chosen(choice, test.id, str(r.get("name", n))) for n, r in enumerate(rows, 1)):
                return True
    return False
