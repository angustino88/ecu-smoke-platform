import pytest

from ecu_smoke.can.crc import CRC8_P01
from ecu_smoke.errors import NotSetUp, SpecError
from ecu_smoke.report.spec import specification, step_reference
from ecu_smoke.spec.types import parse_count, parse_duration
from ecu_smoke.spec.variables import resolve


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("500ms", 0.5), ("2 s", 2), ("1min", 60), ("300ms * 0.5", 0.15), ("300ms + 1s", 1.3)],
)
def test_duration(text, seconds):
    assert parse_duration(text) == pytest.approx(seconds)


@pytest.mark.parametrize("value", [500, "500", "fast", "-1s", "1s +", None])
def test_wrong_duration(value):
    with pytest.raises(ValueError, match="not a time"):
        parse_duration(value)


def test_count():
    assert [parse_count(v) for v in ("3 - 1", "2 + 1", "4", 5)] == [2, 3, 4, 5]


def test_placeholders():
    scope = {"row": {"did": 0xF190, "steps": [1]}, "a": "300ms"}
    assert resolve("${row.steps}", scope) == [1]
    assert resolve("22 ${row.did:04X}", scope) == "22 F190"
    assert resolve({"x": ["${a} + 1s"]}, scope) == {"x": ["300ms + 1s"]}
    assert resolve("${saved.x}", scope) == "${saved.x}"
    with pytest.raises(NotSetUp, match="row.dtc is missing"):
        resolve("${row.dtc}", scope)


def test_checksum_has_the_values_that_autosar_publishes():
    """PRS E2E protocol R24-11, tables 6.6 and 6.7"""
    assert CRC8_P01(bytes([0x23, 1]) + bytes(7)) == 0xCC
    assert CRC8_P01(bytes([0x23, 1, 1]) + bytes(6)) == 0x91


def _plan(files, step):
    files.tests(f"tests:\n  - {{id: A-001, title: t, steps: [{step}]}}")
    return files.plan()[0]


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        ("{can.sginal: {}}", "Did you mean can.signal?"),
        ("{wait: 500}", "500 is not a time"),
        ("{wait: {tim: 1s}}", "tim"),
        ("{can.signal: {message: BodyCmd, signal: Lock, value: 1}}", "has no signal Lock"),
        ("{can.expect: {message: BodyCmd, within: 1s}}", "not sent by BCM"),
        ("{t32.write: {variable: Vehicle_Speed, value: 1}}", "not in `writable"),
        ("{uds.raw: 2E 01 10 00}", "not in `writable"),
        ("{uds.write: {did: 0x1FFFF, data: '00'}}", "less than or equal to 65535"),
        ("{use: nothing}", "there is no block nothing"),
        ("{cmd.run: format}", "no command format"),
    ],
)
def test_mistakes_are_found_before_the_run(files, step, reason):
    planned = _plan(files, step)
    assert planned.status == "invalid"
    assert reason in planned.reason
    assert planned.reason.startswith("steps[1]")


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        ("{wait: '${missing}'}", "missing is missing in the project data"),
        ("{io.set: {line: IGNITION, active: true}}", "the bench has no line:IGNITION"),
        ("{uds.unlock: 1}", "uds.security is missing"),
    ],
)
def test_missing_data_is_not_set_up(files, step, reason):
    planned = _plan(files, step)
    assert (planned.status, reason in planned.reason) == ("not set up", True)


def test_blocks_that_use_each_other(files):
    files.tests(
        "blocks: {a: {steps: [{use: b}]}, b: {steps: [{use: a}]}}\n"
        "tests: [{id: A-001, title: t, steps: [{use: a}]}]"
    )
    assert "in a circle" in files.plan()[0].reason


def test_rows_levels_and_skipped_tests(files):
    files.project_data["lists"] = {"lamps": [{"name": "L", "smoke": True}, {"name": "R"}]}
    files.project_data["skip"] = {"A-002": "Needs a new relay"}
    files.tests(
        "tests:\n"
        "- {id: A-001, title: t, for_each: lamps, smoke_if: smoke, steps: [{wait: 1ms}]}\n"
        "- {id: A-002, title: t, level: smoke, steps: [{wait: 1ms}]}\n"
        "- {id: A-003, title: t, for_each: doors, steps: [{wait: 1ms}]}"
    )
    assert [(p.key, p.status) for p in files.plan()] == [
        ("A-001[L]", "ready"),
        ("A-001[R]", "ready"),
        ("A-002", "skipped"),
        ("A-003", "not set up"),
    ]
    assert [p.key for p in files.plan(level="smoke")] == ["A-001[L]", "A-002"]
    with pytest.raises(SpecError, match="no test, component or tag B"):
        files.plan(only=["B"])


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("tests: []\ntests: []", "'tests' is there twice"),
        ("tests: [{id: A-001, title: t, steps: [{x: {on: 1}}]}]", "reads 'on' as yes or no"),
        ("tests: [{id: a1, title: t, steps: [{wait: 1s}]}]", "tests.0.id"),
    ],
)
def test_wrong_files(files, text, reason):
    files.tests(text)
    with pytest.raises(SpecError, match=reason):
        files.load()


def test_same_id_twice(files):
    text = "tests: [{id: A-001, title: t, steps: [{wait: 1s}]}]"
    files.tests(text)
    files.tests(text, "other.yaml")
    with pytest.raises(SpecError, match="A-001 is already in"):
        files.load()


def test_same_dtc_twice(files):
    files.project_data["lists"] = {"faults": [{"dtc": 1}, {"dtc": 1}]}
    with pytest.raises(SpecError, match="rows 1 and 2 have DTC 0x000001"):
        files.load()


def test_specification(files):
    files.tests(
        "blocks: {go: {description: 'Go to ${input.x}', inputs: {x: null}, steps: [{wait: 1s}]}}\n"
        "tests: [{id: A-001, title: Title, objective: Why, steps: [{use: {block: go, x: home}},"
        " {t32.expect: {variable: '${name}', equals: 2, within: 1s}}]}]"
    )
    text = specification(files.load()[2])
    assert "### A-001: Title" in text
    assert "| 1 | Go to home |  |\n| 1.1 | Wait 1s |  |" in text
    assert "| 2 | Read `name` | 2 within 1s |" in text


def test_every_step_is_documented():
    assert "| `within` |" in step_reference()
