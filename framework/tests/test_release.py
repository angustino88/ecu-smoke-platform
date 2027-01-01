import json
from datetime import date, timedelta

import pytest

from ecu_smoke.cli import main
from ecu_smoke.engine.plan import PlannedTest
from ecu_smoke.engine.release import evaluate
from ecu_smoke.engine.results import RunResult, StageResult, StepResult, TestResult
from ecu_smoke.errors import SpecError
from ecu_smoke.report import html, junit
from ecu_smoke.report.lint import lint
from ecu_smoke.report.spec import document, specification
from ecu_smoke.spec import trace
from ecu_smoke.spec.files import load_tests
from ecu_smoke.spec.models import Release, TestCase

CSV = """\
ID;Title;ASIL;Verified by
SWR-1;The ECU starts;QM;Smoke
SWR-2;The speed is right;ASIL B(D);Smoke
SWR-3;Nobody tests this;B;Smoke
SWR-4;Checked by a review;D;Review
"""
TESTS = """\
tests:
  - id: A-001
    title: First
    level: smoke
    objective: o
    methods: [requirements]
    design: [requirements-analysis]
    references: [SWR-1]
    status: approved
    before_each: false
    steps: [{wait: 1ms}]
  - {id: A-002, title: Second, references: [SWR-2, SWR-9], steps: [{wait: 1ms}]}
  - {id: A-003, title: Third, steps: [{wait: "${missing}"}]}
"""


@pytest.fixture
def traced(files):
    files.tests(TESTS)
    (files.folder / "software.csv").write_text(CSV, encoding="utf-8-sig")
    files.project_data["requirements"] = {
        "software": {"file": "software.csv", "ids": "SWR-*", "only": {"Verified by": ["Smoke"]}}
    }
    return files


# ---- Requirements


def test_a_file_with_requirements(traced):
    project, *_ = traced.load()
    found = trace.load(project)
    assert {k: r.asil for k, r in found.items()} == {"SWR-1": "QM", "SWR-2": "B(D)", "SWR-3": "B"}
    assert trace.highest(["QM", "", "B(D)", "A"]) == "B(D)"
    assert trace.highest([]) == ""
    assert sorted(["", "D", "QM", "B(D)", "A"], key=trace.rank) == ["", "QM", "A", "B(D)", "D"]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Key,Title\nSWR-1,x\n", "there is no column ID. There are: Key, Title"),
        ("ID,ASIL\nSWR-1,E\n", "line 2: E is not an ASIL"),
        ("ID\nSWR-1\nSWR-1\n", "SWR-1 is there twice"),
        ("ID\nSYS-1\n", "SYS-1 does not look like SWR-*"),
        ("ID,Title\n,x\n", "line 2: the ID is missing"),
    ],
)
def test_a_wrong_file_with_requirements(traced, text, reason):
    traced.project_data["requirements"] = {"software": {"file": "software.csv", "ids": "SWR-*"}}
    (traced.folder / "software.csv").write_text(text)
    with pytest.raises(SpecError) as error:
        trace.load(traced.load()[0])
    assert reason in str(error.value)


def test_a_named_column_must_be_there(traced):
    traced.project_data["requirements"]["software"]["columns"] = {"title": "Summary"}
    with pytest.raises(SpecError, match="no column Summary"):
        trace.load(traced.load()[0])


def test_a_test_with_a_reference_for_one_row_only(traced):
    project, *_ = traced.load()
    references = {"A-001[x]": ["SWR-1"], "A-001[y]": [], "A-002": []}
    assert trace.trace(project, trace.load(project), references, {}).without == ["A-002"]


@pytest.mark.parametrize(
    ("tests", "state"),
    [
        ([], "no test"),
        (["passed", "passed"], "passed"),
        (["passed", "skipped"], "passed"),
        (["skipped"], "open"),
        (["passed", "not set up"], "open"),
        (["passed", "not run"], "open"),
        (["passed", "error"], "failed"),
        (["ready"], "ready"),
        (["ready", "not set up"], "open"),
    ],
)
def test_state_of_a_requirement(tests, state):
    assert trace.state_of(tests) == state


def test_a_run_says_what_it_means_for_each_requirement(traced):
    result = traced.run()
    assert {r["id"]: r["state"] for r in result.requirements} == {
        "SWR-1": "passed",
        "SWR-2": "passed",
        "SWR-3": "no test",
    }
    assert result.tests[1].asil == "B(D)"
    assert result.release is None
    assert "Nobody tests this" in html.render(result)
    assert b'name="asil" value="B(D)"' in junit.render(result)
    json.dumps(result.as_dict())


def _args(files, command, *more):
    files.load()
    folder = files.folder
    return [
        command,
        *("-t", str(folder / "suite"), "-p", str(folder / "project.yaml")),
        *more,
    ]


def test_trace_command(traced, tmp_path, capsys):
    bench = ["-b", str(tmp_path / "bench.yaml")]
    assert main(_args(traced, "trace", *bench)) == 1
    out, err = capsys.readouterr()
    assert "2 of 3 requirements have a test" in out
    assert "| SWR-3 | B | Nobody tests this | No test |  |" in out
    assert "SWR-9: A-002" in out
    assert "no test     SWR-3" in err

    main(_args(traced, "run", *bench, "-o", str(tmp_path / "out"), "A-001"))
    result = ["-r", str(tmp_path / "out" / "result.json"), "-o", str(tmp_path / "trace.csv")]
    assert main(_args(traced, "trace", *bench, *result)) == 1
    lines = (tmp_path / "trace.csv").read_text().splitlines()
    assert "SWR-1,QM,The ECU starts,passed,A-001,passed" in lines
    assert "SWR-2,B(D),The speed is right,open,A-002,not run" in lines  # has a test, did not run


def test_trace_needs_a_result_of_a_run(traced, capsys):
    assert main(_args(traced, "trace", "-r", str(traced.folder / "project.yaml"))) == 2
    assert "is not the result.json of a run" in capsys.readouterr().err


def test_the_specification_shows_requirements_without_a_test(traced):
    project, *_ = traced.load()
    text = specification(load_tests(project), project)
    assert "| SWR-3 | B | Nobody tests this | **No test** |" in text
    assert "- **Method:** Requirements-based test" in text
    assert "- **Status:** Approved" in text
    assert "- **Highest ASIL:** B(D)" in text
    page = document(load_tests(project), project)
    assert "Nobody tests this" in page and "Analysis of requirements" in page


# ---- Release


def _result(*tests, **more):
    found = RunResult("p", "b", "2030-05-10T08:00:00+00:00", **more)
    for key, verdict in tests:
        name, _, row = key.partition("[")
        found.tests.append(
            TestResult(name, row.removesuffix("]"), "", "", "", verdict=verdict, reason="why")
        )
    return found


def _planned(*keys, **more):
    step = {"steps": [{"wait": "1s"}], "title": "t"}
    found = []
    for key in keys:
        name, _, row = key.partition("[")
        test = TestCase.model_validate({"id": name, **step, **more})
        found.append(PlannedTest(test, row.removesuffix("]")))
    return found


def _open(result, release, expected):
    decision = evaluate(result, Release.model_validate(release), expected)
    assert decision.met == all(c.met for c in decision.criteria)
    return [text for c in decision.criteria for text in c.open]


def test_everything_is_met():
    assert not _open(_result(("A-001", "passed")), {}, _planned("A-001"))


def test_a_passed_run_can_still_miss_tests():
    """The reason for release criteria: this run has the verdict `passed`."""
    result = _result(("A-001", "passed"), ("A-002", "not set up"))
    assert result.verdict == "passed"
    assert _open(result, {}, _planned("A-001", "A-002", "A-003[x]")) == [
        "A-002: not set up, why",
        "A-003[x]: not part of this run",
    ]


def test_a_test_that_is_switched_off_has_a_reason():
    planned = _planned("A-001", "A-002")
    planned[1].status = "skipped"
    assert not _open(_result(("A-001", "passed"), ("A-002", "skipped")), {}, planned)
    only_skipped = _open(_result(("A-002", "skipped")), {}, planned[1:])
    assert only_skipped == ["not one test has passed"]


def test_a_failure_in_one_stage_does_not_hide():
    result = _result(("A-001", "failed"), ("A-001", "passed"), ("A-002", "passed"))
    assert _open(result, {}, _planned("A-001", "A-002")) == ["A-001: failed, why"]
    again = _result(("A-001", "passed"), ("A-001", "not run"))
    assert not _open(again, {}, _planned("A-001"))


def test_stages():
    result = _result(("A-001", "passed"))
    own = StepResult("cmd.run", "", "", 0, "steps", "failed")
    result.stages = [
        StageResult("Flash", "error", "no device", steps=[own]),
        StageResult("Time", "error", "too long"),
        StageResult("Only after a failure", "not run", "runs only after failure"),
    ]
    assert _open(result, {}, _planned("A-001")) == [
        "stage Flash: error, no device",
        "stage Time: error, too long",
    ]


def test_a_failed_stage_with_a_deviation_for_its_test():
    result = _result(("A-001", "passed"), ("A-002", "failed"))
    suite = StepResult("suite.run", "", "", 0, "steps", "failed")
    result.stages = [StageResult("Tests", "failed", "tests: 1 failed", steps=[suite])]
    release = {"deviations": {"A-002": {"reason": "Known problem", "approved_by": "QA"}}}
    assert not _open(result, release, _planned("A-001", "A-002"))


def test_a_deviation_has_an_end():
    result = _result(("A-001", "passed"), ("A-002[x]", "failed"))
    planned = _planned("A-001", "A-002[x]")
    one = {"reason": "Known problem", "approved_by": "QA", "until": "2030-05-10"}
    release = Release.model_validate({"deviations": {"A-002[x]": one}})
    decision = evaluate(result, release, planned)
    assert decision.met
    assert decision.criteria[1].accepted == [
        "A-002[x]: failed, why (Known problem. Accepted by QA, until 2030-05-10)"
    ]
    one["until"] = "2030-05-09"
    assert (
        "the deviation has ended on 2030-05-09"
        in _open(result, {"deviations": {"A-*": one}}, planned).pop()
    )
    other_row = {"deviations": {"A-002[y]": one | {"until": None}}}
    assert _open(result, other_row, planned) == ["A-002[x]: failed, why"]


def test_more_criteria():
    result = _result(("A-001", "passed"), simulated=True)
    everything = {"requirements": True, "approved": True, "calibrated": True}
    assert _open(result, everything, _planned("A-001")) == [
        "the project names no file with requirements",
        "A-001: draft",
        "the bench file names no equipment",
        "the ECU was simulated",
    ]
    result.simulated = False
    result.requirements = [{"id": "SWR-1", "state": "passed"}, {"id": "SWR-2", "state": "open"}]
    result.equipment = [{"name": "dmm", "valid": False, "calibrated_until": "2030-01-01"}]
    planned = _planned("A-001", status="approved")
    assert _open(result, everything, planned) == [
        "SWR-2: open",
        "dmm: calibration has ended on 2030-01-01",
    ]
    planned[0].layer = "web"
    assert "A-001: web page, not reviewed" in _open(result, {"approved": True}, planned)


def test_release_of_a_real_run(traced, tmp_path, capsys):
    traced.project_data["release"] = {"level": "smoke", "approved": True}
    yesterday = date.today() - timedelta(days=1)
    traced.bench_data["equipment"] = {
        "dmm": {"serial": "S-1", "calibrated_until": str(yesterday)},
        "supply": {"about": "No measuring device"},
    }
    run = ["run", "-b", str(tmp_path / "bench.yaml"), "-o", str(tmp_path / "out")]
    assert main(_args(traced, *run)) == 0
    assert "Release criteria: NOT met" in capsys.readouterr().out
    assert main(_args(traced, *run, "--release")) == 1
    data = json.loads((tmp_path / "out" / "result.json").read_text("utf-8"))
    assert [c["name"] for c in data["release"]["criteria"] if not c["met"]] == [
        "The run was on real hardware"
    ]
    assert [e["valid"] for e in data["equipment"]] == [False, True]
    page = (tmp_path / "out" / "report.html").read_text("utf-8")
    assert "the ECU was simulated" in page and f"ended {yesterday}" in page

    traced.project_data["release"]["simulation"] = True
    assert main(_args(traced, *run, "--release")) == 0
    assert main(_args(traced, *run, "--release", "--repeat", "2")) == 2
    del traced.project_data["release"]
    assert main(_args(traced, *run, "--release")) == 2


def test_a_wrong_file_is_found_before_the_ecu_gets_power(traced):
    (traced.folder / "software.csv").unlink()
    with pytest.raises(SpecError, match="software.csv: this file does not exist"):
        traced.run()


def test_a_deviation_for_nothing_gives_a_hint(traced, tmp_path, capsys):
    one = {"reason": "Known problem", "approved_by": "QA"}
    traced.project_data["release"] = {"deviations": {"A-002": one, "SWR-3": one, "B-001": one}}
    main(_args(traced, "validate", "-b", str(tmp_path / "bench.yaml")))
    out = capsys.readouterr().out
    assert "release.deviations.B-001: there is no test" in out
    assert "deviations.A-002" not in out and "deviations.SWR-3" not in out


# ---- Quality of the tests


def test_lint(traced, capsys):
    project, _, tests = traced.load()
    found = {(f.test, f.rule) for f in lint(tests, project)}
    assert {rule for test, rule in found if test == "A-001"} == {"check", "owner"}
    assert ("A-003", "references") in found and ("A-002", "references") not in found
    project.references = {"A-003[x]": ["SWR-3"]}
    assert ("A-003", "references") not in {(f.test, f.rule) for f in lint(tests, project)}
    assert main(_args(traced, "lint", "--ignore", "check", "--ignore", "owner")) == 1
    assert "1 of 3 tests have no finding" in capsys.readouterr().out
    assert main(_args(traced, "lint", "--ignore", "nothing")) == 2


def test_lint_finds_a_check_inside_of_a_block(files):
    files.tests("""
blocks: {look: {steps: [{can.expect: {message: BodyStatus, within: 1s}}]}}
tests:
  - {id: A-001, title: t, steps: [{use: look}]}
  - {id: A-002, title: u, steps: [{can.restbus: start}]}""")
    *_, tests = files.load()
    assert [f.test for f in lint(tests) if f.rule == "check"] == ["A-002"]
