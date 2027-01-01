"""Compares a run with what the project wants before a release.

A run is `passed` if nothing has failed. That is not enough to release a build: tests can be missing
because nobody has filled in their data, or a requirement can have no test. This says so. It never
changes a verdict, and a person still decides.
"""

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

from ecu_smoke.engine.plan import PlannedTest
from ecu_smoke.engine.results import Criterion, ReleaseResult, RunResult, TestResult
from ecu_smoke.spec.adjust import chosen
from ecu_smoke.spec.models import BenchConfig, Project, Release
from ecu_smoke.spec.trace import Requirement, as_rows, highest, trace

WORST = ("failed", "error", "canceled", "passed", "not run", "not set up", "skipped")
"""A test can run in two stages. A failure in one of them must not hide behind the other."""


def worst(tests: Iterable[TestResult]) -> dict[str, TestResult]:
    found: dict[str, TestResult] = {}
    for test in tests:
        old = found.setdefault(test.key, test)
        if WORST.index(test.verdict) < WORST.index(old.verdict):
            found[test.key] = test
    return found


def equipment(bench: BenchConfig, day: date) -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            **item.model_dump(mode="json"),
            "valid": item.calibrated_until is None or day <= item.calibrated_until,
        }
        for name, item in bench.equipment.items()
    ]


def add_requirements(
    result: RunResult,
    project: Project,
    requirements: Mapping[str, Requirement],
    everything: Iterable[PlannedTest],
) -> None:
    """What the run says about each requirement, and the ASIL of each test. `everything`: also the
    tests that this run did not want, so that a requirement does not look as if it had no test"""
    for test in result.tests:
        known = [requirements[r].asil for r in test.references if r in requirements]
        test.asil = highest(known)
    found = trace(
        project,
        requirements,
        {item.key: item.test.references for item in everything},
        {key: test.verdict for key, test in worst(result.tests).items()},
    )
    result.requirements = as_rows(found)


def unknown_deviations(
    project: Project, tests: Iterable[str], requirements: Iterable[str]
) -> list[str]:
    """Deviations that accept nothing, such as one with a typing error"""
    given = project.release.deviations if project.release else {}
    known = [*tests, *requirements]
    return [
        f"release.deviations.{name}: there is no test and no requirement with this name"
        for name in given
        if not any(chosen(name.partition("[")[0], one) for one in known)
    ]


class _Criteria:
    """Collects what is open, and takes out what a deviation accepts."""

    def __init__(self, release: Release, day: date) -> None:
        self.found: list[Criterion] = []
        self._deviations = release.deviations
        self._day = day

    def add(self, name: str, problems: Iterable[tuple[str, str]]) -> None:
        """`problems`: what is open, and why"""
        criterion = Criterion(name, True)
        for what, why in problems:
            text = f"{what}: {why}" if what else why
            accepted, note = self._accepted(what)
            (criterion.accepted if accepted else criterion.open).append(text + note)
        criterion.met = not criterion.open
        self.found.append(criterion)

    def _accepted(self, what: str) -> tuple[bool, str]:
        test, _, row = what.partition("[")
        notes = ""
        for name, deviation in self._deviations.items():
            if what and (name == what or chosen(name, test, row.removesuffix("]"))):
                if deviation.until and self._day > deviation.until:
                    notes = f" (the deviation has ended on {deviation.until})"
                    continue
                end = f", until {deviation.until}" if deviation.until else ""
                return True, f" ({deviation.reason}. Accepted by {deviation.approved_by}{end})"
        return False, notes


def evaluate(result: RunResult, release: Release, expected: Iterable[PlannedTest]) -> ReleaseResult:
    """`expected`: every test that the level of the release has, also if this run did not want it"""
    wanted = list(expected)
    criteria = _Criteria(release, datetime.fromisoformat(result.started).date())
    tests = worst(result.tests)

    def without_result() -> Iterable[tuple[str, str]]:
        if not any(test.verdict == "passed" for test in tests.values()):
            yield "", "not one test has passed"
        for item in wanted:
            test = tests.get(item.key)
            if item.status == "skipped":
                continue  # switched off, with a reason that the report shows
            if test is None:
                yield item.key, "not part of this run"
            elif test.verdict in ("not run", "not set up", "canceled"):
                yield item.key, f"{test.verdict}, {test.reason}"

    def wrong() -> Iterable[tuple[str, str]]:
        if result.problem:
            yield "", result.problem
        if result.unsafe:
            yield "", result.unsafe
        for key, test in tests.items():
            if test.verdict in ("failed", "error"):
                yield key, f"{test.verdict}, {test.reason}"
        for stage in result.stages:
            # A stage that has only failed because of its tests is already in the list above.
            own = [s for s in stage.steps if s.verdict != "passed" and s.name != "suite.run"]
            if stage.verdict in ("canceled", "not set up") or (
                stage.verdict in ("failed", "error")
                and (own or not any(s.verdict != "passed" for s in stage.steps))
            ):
                yield "", f"stage {stage.id}: {stage.verdict}, {stage.reason}"

    criteria.add(f"Every test of the level {release.level} has a result", without_result())
    criteria.add("No test and no stage has failed", wrong())
    if release.requirements:
        open_ones = [
            (r["id"], r["state"]) for r in result.requirements if r["state"] != "passed"
        ] or ([] if result.requirements else [("", "the project names no file with requirements")])
        criteria.add("Every requirement has passed", open_ones)
    if release.approved:
        drafts = dict.fromkeys(
            # What somebody has typed in on the web page was not reviewed in Git.
            (item.test.id, "web page, not reviewed" if item.layer == "web" else "draft")
            for item in wanted
            if item.status != "skipped" and (item.test.status != "approved" or item.layer == "web")
        )
        criteria.add("Every test is approved", drafts)
    if release.calibrated:
        old = [
            (e["name"], f"calibration has ended on {e['calibrated_until']}")
            for e in result.equipment
            if not e["valid"]
        ] or ([] if result.equipment else [("", "the bench file names no equipment")])
        criteria.add("The equipment of the bench is calibrated", old)
    if not release.simulation:
        simulated = [("", "the ECU was simulated")] if result.simulated else []
        criteria.add("The run was on real hardware", simulated)
    return ReleaseResult(release.level, all(c.met for c in criteria.found), criteria.found)
