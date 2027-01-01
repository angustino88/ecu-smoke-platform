"""Checks the test cases themselves, as a reviewer would. `validate` says whether a test can run,
and this says whether it is a good one."""

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from ecu_smoke.report.spec import rows
from ecu_smoke.spec.adjust import chosen
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.models import Project, TestCase

RULES = {
    "check": "The test has a step that can fail because of the ECU",
    "title": "No other test has the same title",
    "objective": "It says why it exists",
    "methods": "It says what kind of test it is",
    "design": "It says how its values and steps were found",
    "references": "It names a requirement or a rule",
    "owner": "Somebody keeps it up to date",
}


@dataclass
class Finding:
    test: str
    rule: str
    text: str


def lint(
    tests: TestSet, project: Project | None = None, ignore: Iterable[str] = ()
) -> list[Finding]:
    left_out = set(ignore)
    titles = Counter(test.title for test in tests.tests.values())
    return [
        Finding(test.id, rule, text)
        for test in tests.tests.values()
        for rule, text in _wrong(tests, test, project, titles)
        if rule not in left_out
    ]


def _wrong(
    tests: TestSet, test: TestCase, project: Project | None, titles: Counter[str]
) -> Iterator[tuple[str, str]]:
    if not any(expected for *_, expected in rows(tests, test.steps)):
        yield "check", "no step checks anything, so it passes with every ECU"
    if titles[test.title] > 1:
        yield "title", "another test has the same title"
    if not test.objective:
        yield "objective", "say in `objective` why it exists"
    if not test.methods:
        yield "methods", "say in `methods` what kind of test it is"
    if not test.design:
        yield "design", "say in `design` how its values and steps were found"
    if not test.references and not _named(project, test):
        yield "references", "name a requirement or a rule in `references`"
    if not test.owner and not tests.team(test.id):
        yield "owner", "give it an `owner`, or its layer a `team`"


def _named(project: Project | None, test: TestCase) -> bool:
    """The project or a layer has given a reference, also for a single row"""
    given = project.references if project else {}
    return any(ids and chosen(name.partition("[")[0], test.id) for name, ids in given.items())
