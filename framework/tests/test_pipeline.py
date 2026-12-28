import pytest

from ecu_smoke.bench import Bench
from ecu_smoke.engine.plan import Planner
from ecu_smoke.engine.runner import Runner
from ecu_smoke.errors import SpecError
from ecu_smoke.report.html import render
from ecu_smoke.spec.files import load_project, parse
from ecu_smoke.spec.models import Pipeline

TESTS = """
tests:
- {id: A-001, title: Good, level: smoke, steps: [{power.on: }, {wait: 1ms}]}
- {id: B-001, title: Bad, steps: [{power.expect: {rail: KL30, quantity: voltage, min: 99}}]}
"""


def _run(files, text, variables=None, ask=None):
    files.tests(TESTS)
    project, config, tests = files.load()
    stages = Planner(tests, project).plan_pipeline(parse(Pipeline, text), variables, config)
    return Runner(Bench(config, project), tests, ask=ask).run_pipeline(stages)


def test_stages_tests_and_conditions(files):
    result = _run(
        files,
        """
        variables: {pause: 10ms}
        stages:
          - {name: Prepare, steps: [power.on, {wait: "${var.pause}"}, {suite.run: smoke}]}
          - {name: Full, steps: [{suite.run: {level: full, only: [B]}}]}
          - {name: Next, steps: [{wait: 1ms}]}
          - {name: Help, when: failure, steps: [{wait: 1ms}]}
          - {name: End, when: always, steps: [power.off]}
        """,
        {"pause": "20ms"},
    )
    assert [(s.id, s.verdict) for s in result.stages] == [
        ("Prepare", "passed"),
        ("Full", "failed"),
        ("Next", "not run"),
        ("Help", "passed"),
        ("End", "passed"),
    ]
    assert result.stages[0].steps[1].text == "Wait 20ms"
    assert [(t.id, t.stage, t.verdict) for t in result.tests] == [
        ("A-001", "Prepare", "passed"),
        ("B-001", "Full", "failed"),
    ]
    assert result.verdict == "failed"
    assert "tests: 1 failed" in render(result)


def test_retries_and_error(files):
    result = _run(
        files,
        "stages: [{name: X, retries: 2, steps: [{t32.expect: {variable: Nothing, equals: 1}}]}]",
    )
    stage = result.stages[0]
    assert (stage.verdict, stage.attempts, result.verdict) == ("error", 3, "error")


def test_a_person_is_asked(files):
    asked = []

    def ask(message, timeout, cancel):
        asked.append((message, timeout))
        return message == "Is it on?", "Kim"

    result = _run(
        files,
        "stages: [{name: X, steps: [{user.confirm: 'Is it on?'}, {user.confirm: 'Is it red?'}]}]",
        ask=ask,
    )
    assert asked == [("Is it on?", 1800), ("Is it red?", 1800)]
    assert (result.verdict, result.stages[0].reason) == ("failed", "Kim answered No")


def test_a_stage_that_is_not_set_up_is_never_a_success(files):
    result = _run(
        files,
        "stages: [{name: A, steps: [{wait: 1ms}]},"
        " {name: B, steps: [{io.set: {line: IGN, active: true}}]}]",
    )
    assert result.verdict == "not set up"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("stages: [{name: A, steps: [{wait: 1s}]}, {name: A, steps: [{wait: 1s}]}]", "own name"),
        ("stages: [{name: A, retries: 1, steps: [{suite.run: smoke}]}]", "cannot have retries"),
        ("stages: []", "at least 1"),
    ],
)
def test_wrong_pipelines(text, reason):
    with pytest.raises(SpecError, match=reason):
        parse(Pipeline, text)


def test_suite_run_only_in_a_stage(files):
    files.tests("tests: [{id: A-001, title: t, steps: [{suite.run: smoke}]}]")
    assert "belongs directly into a stage" in files.plan()[0].reason


def test_data_from_the_web(files):
    files.load()
    path = files.folder / "project.yaml"
    assert load_project(path, {"values": {"start": "1s"}}).values == {"start": "1s"}
    with pytest.raises(SpecError, match="commands can only be changed in the file"):
        load_project(path, {"commands": {}})
