"""`ecu-smoke explain` as text"""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from ecu_smoke.engine.plan import PlannedStep, Planner
from ecu_smoke.errors import SpecError
from ecu_smoke.spec import explain
from ecu_smoke.spec.models import BenchConfig
from ecu_smoke.spec.parameters import shown

MISSING = "missing"


def _table(title: str, lines: Sequence[tuple[str, ...]]) -> list[str]:
    if not lines:
        return []
    widths = [max(map(len, column)) for column in zip(*lines, strict=True)]
    cells = [[x.ljust(w) for x, w in zip(line, widths, strict=True)] for line in lines]
    return ["", title, *(f"  {'  '.join(line)}".rstrip() for line in cells)]


def _short(value: Any, kind: str = "") -> str:
    text = shown(value, kind)
    return text if len(text) <= 40 else f"{text[:37]}..."


def _steps(steps: list[PlannedStep], depth: int = 0) -> Iterator[tuple[str, str]]:
    for step in steps:
        text, expected = step.text
        yield f"{'  ' * depth}{text}", expected
        yield from _steps(step.children, depth + 1)


def _rows(entry: dict[str, Any]) -> str:
    if isinstance(entry["rows"], list):
        return f"{len(entry['rows'])} rows"
    return "from the database" if entry["rows"] else "-"


def everything(planner: Planner) -> str:
    tests, project = planner.tests, planner.project
    lines = [": ".join(filter(None, [project.project, project.title]))]
    lines += _table(
        "Layers, the last one counts",
        [
            (x["key"], x["name"], x["version"], x["team"], f"{x['tests']} tests")
            for x in explain.layers(tests, project)
        ],
    )
    lines += _table(
        "Values",
        [
            (v["name"], _short(v["value"], v["type"]) or "-", v["origin"] or MISSING, v["about"])
            for v in explain.values(tests, project)
        ],
    )
    lines += _table(
        "Lists",
        [
            (x["name"], _rows(x), x["origin"] or MISSING, x["about"])
            for x in explain.lists(tests, project)
        ],
    )
    lines += _table(
        "Changes",
        [(c["kind"], c["what"], c["by"], c["reason"]) for c in explain.changes(tests, project)],
    )
    return "\n".join(lines) + "\n"


def some(planner: Planner, names: Iterable[str], bench: BenchConfig | None = None) -> str:
    """`names`: values, lists and tests"""
    tests, project = planner.tests, planner.project
    values = {v["name"]: v for v in explain.values(tests, project)}
    lists = {x["name"]: x for x in explain.lists(tests, project)}
    lines = []
    for name in names:
        if name in values:
            lines += _value(values[name])
        elif name in lists:
            lines += _list(lists[name])
        elif name in tests.tests:
            lines += _test(planner, name, bench)
        else:
            raise SpecError(f"there is no value, list or test {name}")
    return "\n".join(lines).lstrip("\n") + "\n"


def _users(entry: dict[str, Any]) -> str:
    return f"  used by {', '.join(entry['tests']) or 'no test'}"


def _value(value: dict[str, Any]) -> list[str]:
    said = [(x["from"], _short(x["value"], value["type"])) for x in value["said"]]
    if value["default"] is not None:
        said.insert(0, ("default", _short(value["default"], value["type"])))
    title = ": ".join(filter(None, [value["name"], value["about"]]))
    return [*_table(title, said or [(MISSING, "")]), _users(value)]


def _list(entry: dict[str, Any]) -> list[str]:
    found = [(row, ", ".join(who)) for row, who in entry["origins"].items()]
    title = ": ".join(filter(None, [entry["name"], entry["about"]]))
    return [*_table(title, found or [(_rows(entry), entry["origin"] or MISSING)]), _users(entry)]


def _test(planner: Planner, name: str, bench: BenchConfig | None) -> list[str]:
    tests, test = planner.tests, planner.tests.tests[name]
    lines = ["", f"{name}: {test.title}", f"  from {tests.layer[name]}, {tests.source[name]}"]
    used = explain.used_by(tests, test, planner.project)
    lines += _table(
        "Values",
        [(v["name"], _short(v["value"], v["type"]) or "-", v["origin"] or MISSING) for v in used],
    )
    for planned in planner.plan(bench, only=[name]):
        lines += ["", ": ".join(filter(None, [planned.key, planned.status, planned.reason]))]
        lines += [f"  adjusted by {text}" for text in planned.adjusted]
        parts = [*planned.setup, *planned.steps, *planned.teardown]
        lines += _table("", list(_steps(parts)))[2:]
    return lines
