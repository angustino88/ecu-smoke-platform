"""JUnit XML, which test management and CI tools read."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Sequence

from ecu_smoke.engine.results import RunResult, StageResult, TestResult

_NOT_ALLOWED = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _clean(text: object) -> str:
    """An ECU can answer with characters that XML does not know."""
    return _NOT_ALLOWED.sub("\ufffd", str(text))


def _case(suite: ET.Element, result: TestResult | StageResult, group: str, name: str) -> None:
    case = ET.SubElement(
        suite, "testcase", classname=group, name=_clean(name), time=f"{result.duration:.3f}"
    )
    if isinstance(result, TestResult):
        pairs = [("requirement", r) for r in result.references]
        pairs += [("tag", t) for t in result.tags]
        pairs += [("method", m) for m in result.methods]
        for name in ("asil", "status", "owner"):
            pairs += [(name, getattr(result, name))] if getattr(result, name) else []
        pairs += [("layer", result.layer)] if result.layer else []
        pairs += [("adjusted", text) for text in result.adjusted]
        pairs += [
            (f"measured: {m.name}", f"{m.value:g} {m.unit}".rstrip())
            for step in result.steps
            for m in step.measurements
        ]
        if pairs:
            box = ET.SubElement(case, "properties")
            for key, value in pairs:
                ET.SubElement(box, "property", name=_clean(key), value=_clean(value))
    kinds = {"passed": None, "failed": "failure", "error": "error", "canceled": "error"}
    kind = kinds.get(result.verdict, "skipped")
    if kind:
        ET.SubElement(case, kind, message=_clean(result.reason or result.verdict))
    lines = [
        f"{step.start:9.3f}  {'  ' * step.depth}{step.text}: {step.verdict} {step.detail}".rstrip()
        for step in result.steps
    ]
    if lines:
        ET.SubElement(case, "system-out").text = _clean("\n".join(lines))


def render(result: RunResult) -> bytes:
    root = ET.Element("testsuites", name=result.project, time=f"{result.duration:.3f}")
    groups = dict.fromkeys(test.component for test in result.tests)
    parts: list[tuple[str, Sequence[TestResult | StageResult]]] = [
        (name, [t for t in result.tests if t.component == name]) for name in groups
    ]
    # A stage without tests, such as flashing, can fail too.
    stages = [s for s in result.stages if s.verdict not in ("passed", "not run")]
    if stages:
        parts.append(("Stages", stages))
    for name, tests in parts:
        found = [t.verdict for t in tests]
        failures, errors = found.count("failed"), found.count("error") + found.count("canceled")
        skipped = len(found) - found.count("passed") - failures - errors
        suite = ET.SubElement(
            root,
            "testsuite",
            name=result.components.get(name, name),
            tests=str(len(tests)),
            failures=str(failures),
            errors=str(errors),
            skipped=str(skipped),
            time=f"{sum(t.duration for t in tests):.3f}",
            timestamp=result.started,
            hostname=result.bench,
        )
        for test in tests:
            title = f"{test.key} {test.title}" if isinstance(test, TestResult) else test.id
            _case(suite, test, f"{result.project}.{name}", title)
    if result.problem:
        suite = ET.SubElement(root, "testsuite", name="Bench", tests="1", errors="1")
        case = ET.SubElement(suite, "testcase", classname=result.project, name=result.bench)
        ET.SubElement(case, "error", message=_clean(result.problem))
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
