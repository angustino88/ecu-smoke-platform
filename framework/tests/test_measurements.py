"""Measured values, what is kept of a failure, and the files of a run"""

import csv
import json
import logging
import xml.etree.ElementTree as ET

import pytest

from ecu_smoke.engine.measure import MOST_SAMPLES, Curve, measurement, thin
from ecu_smoke.engine.results import RunResult, StepResult, TestResult
from ecu_smoke.errors import SpecError
from ecu_smoke.report import junit, write
from ecu_smoke.report.charts import ticks
from ecu_smoke.report.stability import stability

FAILS = """
tests:
- id: A-001
  title: The current is low
  references: ["SYS-REQ-7"]
  owner: Body team
  tags: [supply]
  steps:
    - can.restbus: start
    - power.cycle:
    - can.expect: {message: BodyStatus, within: 1s, since: power_on}
    - can.cycle: {message: BodyStatus, cycle: 20ms}
    - power.expect: {rail: KL30, quantity: current, max: 0.0001}
"""


def test_the_limits_decide_and_the_check_can_overrule_them():
    assert measurement("a", 5, "V", 4, 6).verdict == "passed"
    assert measurement("a", 7, "V", 4, 6).verdict == "failed"
    assert measurement("a", 7).verdict == "info"
    assert measurement("a", 5, "V", 4, 6, good=False).verdict == "failed"  # did not hold
    assert measurement("a", 0.1 + 0.2).value == 0.3


def test_a_long_curve_keeps_its_peaks():
    points = [(n / 100, 1.0) for n in range(10_000)]
    points[5_003] = (50.03, 9.0)
    short = thin(points)
    assert len(short) <= MOST_SAMPLES + 2
    assert (50.03, 9.0) in short and short[0] == points[0] and short[-1] == points[-1]
    curve = Curve()
    for time, value in [(0, 1), (1, 1), (2, 1), (3, 2)]:
        curve.add(time, value)
    assert curve.points == [(0, 1), (2, 1), (3, 2)]


def test_ticks_are_round():
    assert ticks(0, 2.6) == [0, 1, 2]
    assert ticks(97.3, 104) == [98, 100, 102, 104]
    assert ticks(5, 5) == [5]


def test_a_failure_leaves_values_evidence_and_files(files, tmp_path):
    files.tests(FAILS)
    events = []
    output = tmp_path / "out"
    result = files.run(listener=lambda kind, data: events.append((kind, data)), output=output)
    write(result, output)
    (test,) = result.tests
    assert test.verdict == "failed"

    found = {m.name: m for step in test.steps for m in step.measurements}
    cycle = found["BodyStatus: cycle time"]
    assert (cycle.unit, cycle.verdict) == ("ms", "passed")
    assert cycle.low < cycle.value < cycle.high and len(cycle.samples) > 5
    assert found["current of KL30"].verdict == "failed"
    assert found["current of KL30"].high == 0.0001

    # The state of the bench at the failure, before the clean up has switched the ECU off
    assert test.evidence["supply"][0]["voltage"] > 13
    names = {line["name"] for line in test.evidence["trace"]}
    assert "BodyStatus" in names and {line["direction"] for line in test.evidence["trace"]} == {
        "from ECU",
        "to ECU",
    }
    assert all(line["time"] <= 0 for line in test.evidence["trace"])

    step = next(d for k, d in events if k == "step" and d["name"] == "power.expect")
    json.dumps(step)  # the agent sends it
    assert step["measurements"][0]["verdict"] == "failed"

    case = ET.parse(output / "junit.xml").find(".//testcase")
    assert case.find("failure").get("message").startswith("current of KL30")
    properties = {p.get("name"): p.get("value") for p in case.iter("property")}
    assert properties["requirement"] == "SYS-REQ-7" and properties["owner"] == "Body team"
    with (output / "measurements.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert rows[-1]["measurement"] == "current of KL30" and rows[-1]["verdict"] == "failed"
    assert "A-001 | Measure the current of KL30 | failed" in (output / "run.log").read_text("utf-8")
    assert not logging.getLogger("ecu_smoke").handlers
    page = (output / "report.html").read_text("utf-8")
    assert "Last frames on the bus" in page and '<svg class="curve"' in page and "SYS-REQ-7" in page


def test_tests_can_be_chosen_by_tag(files):
    files.tests(FAILS + "- {id: A-002, title: t, steps: [{wait: 1ms}]}\n")
    assert [p.key for p in files.plan(only=["tag:supply"])] == ["A-001"]
    with pytest.raises(SpecError, match="tag:lamp"):
        files.plan(only=["tag:lamp"])


def test_junit_survives_strange_characters_and_a_broken_bench():
    result = RunResult("demo", "bench", "2026-01-01T00:00:00+00:00", problem="no \x00 answer")
    result.tests = [
        TestResult("A-1", "", "t", "A", "full", verdict="error", reason="\x07 <b>"),
        TestResult("A-2", "", "t", "A", "full", verdict="not set up", reason="no list"),
    ]
    root = ET.fromstring(junit.render(result))
    suite, bench = root.findall("testsuite")
    assert (suite.get("tests"), suite.get("errors"), suite.get("skipped")) == ("2", "1", "1")
    assert suite.find(".//error").get("message") == "\ufffd <b>"
    assert bench.find(".//error").get("message") == "no \ufffd answer"


def test_stability_finds_a_test_that_changes():
    runs = []
    for number, verdict in enumerate(["passed", "failed", "passed"]):
        step = StepResult("s", "s", "", 0, "steps", "passed")
        step.measurements = [measurement("time", 10.0 + number, "ms")]
        test = TestResult("A-1", "", "t", "A", "full", verdict=verdict, steps=[step])
        runs.append(RunResult("demo", "bench", "2026-01-01T00:00:00+00:00", tests=[test]))
    (found,) = stability(runs)["tests"]
    assert not found["stable"] and found["verdicts"] == {"passed": 2, "failed": 1}
    assert found["measurements"][0] | {} == {
        "name": "time",
        "unit": "ms",
        "count": 3,
        "min": 10.0,
        "mean": 11.0,
        "max": 12.0,
        "deviation": 1.0,
    }


def test_repeat_on_the_command_line(files, tmp_path, capsys):
    from ecu_smoke.cli import main

    files.tests("tests:\n- {id: A-001, title: t, steps: [{wait: 1ms}]}")
    files.load()
    folder = str(tmp_path)
    arguments = ["run", "-t", f"{folder}/suite", "-p", f"{folder}/project.yaml"]
    arguments += ["-b", f"{folder}/bench.yaml", "-o", f"{folder}/out", "--repeat", "2"]
    assert main(arguments) == 0
    assert "2 runs: 1 tests are stable" in capsys.readouterr().out
    assert (tmp_path / "out" / "002" / "junit.xml").exists()
    assert json.loads((tmp_path / "out" / "stability.json").read_text())["runs"] == 2
