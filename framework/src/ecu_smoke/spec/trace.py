"""Requirements and the tests that check them, in both directions.

The requirements stay in codebeamer, DOORS or Excel. A project names a CSV export of them, and a
test names their IDs in `references`. So everybody sees which requirement has no test, and which
test names a requirement that is not there any more.
"""

import csv
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.models import Project, RequirementSource

COLUMNS = {"id": "ID", "title": "Title", "asil": "ASIL"}
ASIL = re.compile(r"(?:ASIL[\s_-]*)?(QM|[A-D])\s*(\([A-D]\))?", re.IGNORECASE)
NO_ASIL = ("", "-", "N/A", "NONE")
ORDER = ("QM", "A", "B", "C", "D")
BAD = ("failed", "error", "canceled")


@dataclass
class Requirement:
    id: str
    title: str
    asil: str  # QM, A to D, B(D) after a decomposition. Empty: the file does not say it
    source: str


def load(project: Project) -> dict[str, Requirement]:
    """All requirements that the project and its layers name"""
    found: dict[str, Requirement] = {}
    for name, source in project.requirements.items():
        path = project.path(source.file)
        for requirement in _read(path, name, source):
            if requirement.id in found:
                raise SpecError(f"{path}: {requirement.id} is there twice")
            found[requirement.id] = requirement
    return found


def _read(path: Path, name: str, source: RequirementSource) -> Iterable[Requirement]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as error:
        raise SpecError(f"{path}: this file does not exist") from error
    except UnicodeDecodeError as error:
        raise SpecError(f"{path}: save this file as UTF-8") from error
    first = text.partition("\n")[0]
    separator = max(",;\t", key=first.count)  # Excel writes a semicolon in many countries
    table = csv.DictReader(text.splitlines(keepends=True), delimiter=separator)
    there = table.fieldnames or []
    columns = COLUMNS | source.columns
    needed = {columns["id"], *source.columns.values(), *source.only}
    if missing := sorted(needed - set(there)):
        raise SpecError(
            f"{path}: there is no column {', '.join(missing)}. There are: {', '.join(there)}"
        )
    for row in table:
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        place = f"{path}, line {table.line_num}"
        cells = {key: (row.get(column) or "").strip() for key, column in columns.items()}
        if any((row[c] or "").strip() not in wanted for c, wanted in source.only.items()):
            continue
        if not cells["id"]:
            raise SpecError(f"{place}: the ID is missing")
        if not fits(source.ids, cells["id"]):
            raise SpecError(f"{place}: {cells['id']} does not look like {source.ids}")
        yield Requirement(cells["id"], cells["title"], _asil(cells["asil"], place), name)


def _asil(text: str, place: str) -> str:
    if text.upper() in NO_ASIL:
        return ""
    if not (match := ASIL.fullmatch(text)):
        raise SpecError(f"{place}: {text} is not an ASIL. Write QM, A, B, C, D or B(D)")
    return (match[1] + (match[2] or "")).upper()


def fits(pattern: str, name: str) -> bool:
    return bool(re.fullmatch(".+".join(map(re.escape, pattern.split("*"))), name))


def rank(asil: str) -> int:
    """B(D) counts as B: that is what this part has to fulfil. Nothing given is the lowest one."""
    return ORDER.index(asil.partition("(")[0]) if asil else -1


def highest(asils: Iterable[str]) -> str:
    return max(asils, key=rank, default="")


@dataclass
class Entry:
    requirement: Requirement
    tests: dict[str, str] = field(default_factory=dict)  # test with its row, and its state
    state: str = "no test"


@dataclass
class Trace:
    entries: list[Entry]
    unknown: dict[str, list[str]]  # reference that should be in a file but is not, and its tests
    without: list[str]  # tests without any reference

    def state(self, name: str) -> list[Entry]:
        return [entry for entry in self.entries if entry.state == name]


def trace(
    project: Project,
    requirements: Mapping[str, Requirement],
    references: Mapping[str, Iterable[str]],
    states: Mapping[str, str],
) -> Trace:
    """`references` and `states`: of each test with its row. A state is a verdict or, before a run,
    what the planner says."""
    entries = {name: Entry(requirement) for name, requirement in requirements.items()}
    unknown: dict[str, list[str]] = {}
    for test, names in references.items():
        for name in names:
            if name in entries:
                entries[name].tests[test] = states.get(test, "not run")
            elif any(fits(source.ids, name) for source in project.requirements.values()):
                unknown.setdefault(name, []).append(test)
    for entry in entries.values():
        entry.state = state_of(entry.tests.values())
    # A test that has a reference for only one of its rows is not without one.
    named: dict[str, bool] = {}
    for test, names in references.items():
        name = test.partition("[")[0]
        named[name] = named.get(name, False) or bool(names)
    return Trace(list(entries.values()), unknown, [name for name, has in named.items() if not has])


def state_of(tests: Iterable[str]) -> str:
    """`passed` needs a passed test and nothing that is still open. A test that is switched off has
    a reason, so it does not count, but it proves nothing either."""
    found = set(tests)
    if not found:
        return "no test"
    if found & set(BAD):
        return "failed"
    counted = found - {"skipped"}
    for good in ("passed", "ready"):  # ready: before a run
        if counted == {good}:
            return good
    return "open"


def as_rows(found: Trace) -> list[dict[str, Any]]:
    """Plain data, for the result of a run"""
    return [
        {**vars(entry.requirement), "state": entry.state, "tests": entry.tests}
        for entry in found.entries
    ]
