"""Writes the test specification from the test files, so that the two can never differ."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ecu_smoke import __version__
from ecu_smoke.engine.plan import split_step
from ecu_smoke.errors import SpecError
from ecu_smoke.report.html import TEMPLATES
from ecu_smoke.spec.adjust import Adjusted, adjusted
from ecu_smoke.spec.explain import used_by
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.links import link
from ecu_smoke.spec.models import Project, TestCase
from ecu_smoke.spec.parameters import shown
from ecu_smoke.spec.trace import Requirement, highest, load
from ecu_smoke.spec.usage import uses
from ecu_smoke.steps import steps


def rows(tests: TestSet, raw_steps: Any, prefix: str = "") -> list[tuple[str, str, str]]:
    """Number, action and expected result of each step. Values of the project stay as names."""
    result = []
    if isinstance(raw_steps, str):
        return [(f"{prefix}1", f"Do the steps of {raw_steps}", "")]
    for number, raw in enumerate(raw_steps, 1):
        place = f"{prefix}{number}"
        name, args = split_step(raw)
        if name == "use":
            block = tests.blocks[args["block"]]
            text, inner, expected = block.description or args["block"], block.steps, ""
            for key, default in block.inputs.items():
                text = text.replace(f"${{input.{key}}}", str(args.get(key, default)))
        else:
            try:
                text, expected = steps()[name].text(args)
            except KeyError as error:
                raise SpecError(f"{name}: the field {error} is missing") from error
            inner = args.get("steps", []) if name in ("group", "repeat", "each") else []
        result.append((place, text, expected))
        result += rows(tests, inner, f"{place}.") if inner else []
    return result


def _names(text: str) -> str:
    """`${row.dtc}` becomes `row.dtc` in code letters."""
    return re.sub(r"\$\{([^}:]+)(?::[^}]+)?\}", r"`\1`", text).replace("\n", " ")


METHODS = {
    "requirements": "Requirements-based test",
    "interface": "Interface test",
    "fault-injection": "Fault injection test",
    "resource-usage": "Resource usage test",
}
DESIGN = {
    "requirements-analysis": "Analysis of requirements",
    "equivalence-classes": "Equivalence classes",
    "boundary-values": "Boundary values",
    "error-guessing": "Error guessing",
    "functional-dependencies": "Functional dependencies",
    "operational-use-cases": "Operational use cases",
}
RULES = [
    "A test has passed only if each step has its expected result. At the first other result it has "
    "failed, and its other steps do not run.",
    "If the bench, a tool or a cable has a problem, the result is error. It says nothing about the "
    "ECU, and the test has to run again.",
    "A test without its project data or device is not set up. It never counts as passed.",
    "After each test, everything that it has changed is put back, also after a failure.",
]
"""What counts for every test, so that no test has to repeat it"""


@dataclass
class Data:
    """One value that a test needs"""

    name: str
    about: str
    value: str = ""  # of the project, or the default
    origin: str = ""  # layer that has given it


@dataclass
class Entry:
    """Everything that the document says about a test"""

    test: TestCase
    run: str
    layer: str
    adjusted: list[str]
    skip: str
    data: list[Data]
    parts: list[tuple[str, list[tuple[str, str, str]]]]
    asil: str = ""  # the highest one of its requirements

    @property
    def methods(self) -> str:
        return ", ".join(METHODS[name] for name in self.test.methods)

    @property
    def design(self) -> str:
        return ", ".join(DESIGN[name] for name in self.test.design)


def _data(tests: TestSet, test: TestCase, project: Project | None) -> list[Data]:
    found, need = [], uses(tests, test, before=False)
    for given in used_by(tests, test, project):
        entry = Data(given["name"], given["about"], origin=given["origin"])
        value, kind = given["value"], given["type"]
        if value is not None:
            nested = isinstance(value, dict | list) and value and kind != "dtcs"
            entry.value = "set" if nested else shown(value, kind)
            entry.value += "" if nested or not given["unit"] else f" {given['unit']}"
        found.append(entry)
    for name in need.build:
        found.append(Data(f"build.{name}", test.data.get(f"build.{name}", "From the build")))
    if test.for_each:
        about = test.data.get(test.for_each) or ", ".join(need.fields)
        found.append(Data(test.for_each, about))
    return found


def describe(
    tests: TestSet,
    test: TestCase,
    project: Project | None = None,
    requirements: Mapping[str, Requirement] | None = None,
) -> Entry:
    changed = adjusted(test, project, tests.team(test.id)) if project else Adjusted(test)
    test = changed.test
    run = "Smoke and full" if test.level == "smoke" else "Full"
    if test.smoke_if:
        run += f". Rows with `{test.smoke_if}` also run in the smoke test"
    parts = [("Before", tests.before.get(test.id, []) + test.setup), ("", test.steps)]
    parts += [("After", test.teardown)]
    new = tests.replaced.get(test.id)
    return Entry(
        test,
        run,
        tests.layer.get(test.id, ""),
        changed.reasons,
        f"replaced by {new}" if new else changed.skip,
        _data(tests, test, project),
        [
            (
                title,
                [(p, _names(a), _names(e)) for p, a, e in rows(tests, raw, f"{title} ".lstrip())],
            )
            for title, raw in parts
        ],
        highest(r.asil for name, r in (requirements or {}).items() if name in test.references),
    )


def _groups(tests: TestSet, project: Project | None) -> list[tuple[str, str, list[Entry]]]:
    """Short name, full name and tests of each component, in the order of the layers"""
    names = {k: v for info in tests.info for k, v in info.components.items()}
    requirements = load(project) if project else {}
    found: dict[str, list[TestCase]] = {}
    for test in tests.tests.values():
        if project and project.components is not None and test.component in names:
            if test.component not in project.components:
                continue
        found.setdefault(test.component, []).append(test)
    order = [*(c for c in names if c in found), *(c for c in found if c not in names)]
    return [
        (
            short,
            names.get(short, short),
            [
                describe(tests, t, project, requirements)
                for t in sorted(found[short], key=lambda t: t.id)
            ],
        )
        for short in order
    ]


def _traced(
    groups: list[tuple[str, str, list[Entry]]], project: Project | None
) -> list[tuple[str, str, str, list[str]]]:
    """Reference, ASIL, title and tests. Requirements without a test too, because these matter"""
    found: dict[str, list[str]] = {}
    for *_, entries in groups:
        for entry in entries:
            for name in entry.test.references:
                found.setdefault(name, []).append(entry.test.id)
    requirements = load(project) if project else {}
    rows = [(r.id, r.asil, r.title, found.get(r.id, [])) for r in requirements.values()]
    others = sorted(name for name in found if name not in requirements)
    return rows + [(name, "", "", found[name]) for name in others]


def _markdown(entry: Entry, links: dict[str, str], many: bool) -> list[str]:
    test = entry.test
    lines = [f"### {test.id}: {test.title}", ""]
    lines += [test.objective, ""] if test.objective else []
    lines += [f"**Does not run:** {entry.skip}", ""] if entry.skip else []
    lines += [f"- **Run:** {entry.run}", f"- **Precondition:** {test.precondition}"]
    lines += [f"- **Method:** {entry.methods}"] if entry.methods else []
    lines += [f"- **Derived by:** {entry.design}"] if entry.design else []
    lines += [f"- **Status:** {test.status.capitalize()}"]
    lines += [f"- **Highest ASIL:** {entry.asil}"] if entry.asil else []
    lines += [f"- **From:** {entry.layer}"] if many else []
    lines += [f"- **Adjusted by** {reason}" for reason in entry.adjusted]
    if test.for_each:
        lines.append(f"- **Runs for each row of:** `{test.for_each}`")
    if test.references:
        shown = [f"[{r}]({url})" if (url := link(r, links)) else r for r in test.references]
        lines.append(f"- **References:** {'; '.join(shown)}")
    lines += ["- **Project data:**"] if entry.data or test.data else []
    for data in entry.data:
        if many:
            value = f" = {data.value} ({data.origin})" if data.value else ""
            lines.append(f"  - `{data.name}`{value}: {data.about}".rstrip(": "))
        else:
            default = f"Default: {data.value}" if data.value else ""
            about = ". ".join(filter(None, [data.about.rstrip("."), default]))
            lines.append(f"  - `{data.name}`: {about}".rstrip(": "))
    lines += ["", "| Step | Action | Expected result |", "|---|---|---|"]
    for _, steps_of_part in entry.parts:
        for place, *texts in steps_of_part:
            cells = " | ".join(text.replace("|", "\\|") for text in texts)
            lines.append(f"| {place} | {cells} |")
    return [*lines, ""]


def specification(tests: TestSet, project: Project | None = None) -> str:
    """As Markdown. With a project: what really runs there, with its values and changes"""
    about = f": {project.title or project.project}" if project else ""
    links = project.reference_links if project else {}
    lines = [f"# Test specification{about}", ""]
    lines += [f"{info.name}, version {info.version}" for info in tests.info]
    lines += [
        "",
        "This file is generated by `ecu-smoke spec`. Change the test files, not this file.",
        "",
        "`row.` means the current row of the list that the test runs for.",
        "",
        "## When a test has passed",
        "",
        *(f"- {rule}" for rule in RULES),
        "",
        "## Overview",
        "",
        "| Component | Tests | In the smoke test | Approved |",
        "|---|---|---|---|",
    ]
    groups = _groups(tests, project)
    for _, name, entries in groups:
        smoke = sum(e.test.level == "smoke" for e in entries)
        approved = sum(e.test.status == "approved" for e in entries)
        lines.append(f"| {name} | {len(entries)} | {smoke} | {approved} |")
    lines += ["", "| Method | Tests |", "|---|---|"]
    everything = [entry for *_, entries in groups for entry in entries]
    for key, title in METHODS.items():
        lines.append(f"| {title} | {sum(key in e.test.methods for e in everything)} |")
    for short, name, entries in groups:
        lines += ["", f"## {short}: {name}", ""]
        for entry in entries:
            lines += _markdown(entry, links, project is not None)
    if traced := _traced(groups, project):
        lines += ["", "## Requirements and rules, and their tests", ""]
        lines += ["| Reference | ASIL | Title | Tests |", "|---|---|---|---|"]
        for name, asil, title, ids in traced:
            cells = [name, asil, title, ", ".join(ids) or "**No test**"]
            lines.append(f"| {' | '.join(cell.replace('|', '\\|') for cell in cells)} |")
    return "\n".join(lines).rstrip() + "\n"


def document(tests: TestSet, project: Project | None = None) -> str:
    """The same as one HTML file, to print or to give to somebody"""
    groups = _groups(tests, project)
    return TEMPLATES.get_template("spec.html").render(
        project=project,
        layers=tests.layers,
        groups=groups,
        methods=METHODS,
        rules=RULES,
        traced=_traced(groups, project),
        links=project.reference_links if project else {},
        version=__version__,
    )


def step_reference() -> str:
    """All steps with their fields, as Markdown"""
    lines = ["# Steps", "", "This file is generated by `ecu-smoke steps --markdown`.", ""]
    for name, cls in sorted(steps().items()):
        schema = cls.model_json_schema()
        lines += [f"## `{name}`", "", " ".join((cls.__doc__ or "").split()), ""]
        if cls.short:
            lines += [f"Short form: `{name}: <{cls.short}>`", ""]
        lines += ["| Field | Value | Needed | Notes |", "|---|---|---|---|"]
        for key, field in schema.get("properties", {}).items():
            needed = "yes" if key in schema.get("required", []) else ""
            note = field.get("description", "").replace("|", "\\|")
            lines.append(f"| `{key}` | {_kind(field)} | {needed} | {note} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _kind(field: dict[str, Any]) -> str:
    if "anyOf" in field:
        return " or ".join(_kind(f) for f in field["anyOf"] if f.get("type") != "null")
    if "enum" in field:
        return ", ".join(f"`{v}`" for v in field["enum"])
    if field.get("examples"):
        return f"such as `{field['examples'][0]}`"
    if field.get("type") == "array":
        return "list"
    if "$ref" in field:
        return "see notes"
    return field.get("type", "any")
