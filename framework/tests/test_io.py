"""The pins of the ECU, error frames and CAN FD, on the simulated bench"""

import time

import can
import pytest

from ecu_smoke.bench import Bench
from ecu_smoke.engine.plan import Planner
from ecu_smoke.engine.runner import Runner

LINES = {
    "DOOR_SWITCH": {"type": "digital-output"},
    "LOW_BEAM": {"type": "digital-input"},
    "TEMPERATURE": {"type": "analog-output", "unit": "V"},
    "WHEEL": {"type": "pwm-output"},
    "FAN": {"type": "pwm-input"},
}
START = """      - can.restbus: start
      - power.cycle:
      - can.expect: {message: BodyStatus, within: 2s}
"""
PINS = """
      - io.set: {line: DOOR_SWITCH, active: true}
      - t32.expect: {variable: Door_Switch, equals: 1, within: 200ms}
      - io.set: {line: TEMPERATURE, value: 2.5}
      - t32.expect: {variable: Temperature_Raw, equals: 2500, tolerance: 25, within: 200ms}
      - io.pwm: {line: WHEEL, frequency: 440}
      - t32.expect: {variable: Wheel_Frequency, equals: 440, tolerance: 5, within: 200ms}
      - io.expect: {line: LOW_BEAM, equals: 0}
      - t32.write: {variable: Low_Beam, value: 1}
      - io.expect: {line: LOW_BEAM, equals: 1, within: 200ms}
      - io.expect: {line: FAN, equals: 0}
      - t32.write: {variable: Fan_Duty, value: 30}
      - io.pwm_expect: {line: FAN, frequency: 200, duty: 30, within: 200ms}
"""


def _file(steps, number=1):
    return f"  - id: A-00{number}\n    title: t\n    steps:\n{START}{steps.lstrip(chr(10))}"


@pytest.fixture
def bench(files):
    files.bench_data["devices"]["ni"] = {"driver": "simulated-io", "lines": LINES}
    files.project_data["writable"]["variables"] += ["Low_Beam", "Fan_Duty"]
    return files


def _run(files, steps, *defects, output=None):
    files.tests("tests:\n" + _file(steps))
    project, config, tests = files.load()
    bench = Bench(config, project, output)
    bench.break_simulation(list(defects))
    [result] = Runner(bench, tests, None).run(Planner(tests, project).plan(config)).tests
    return bench, result


def test_each_kind_of_pin(bench):
    used, result = _run(bench, PINS)
    assert (result.verdict, result.reason) == ("passed", "")
    ecu = used.simulation.ecu
    assert ecu.levels == {"DOOR_SWITCH": 0, "TEMPERATURE": 0, "WHEEL": 0}  # all released
    found = {m.name: (m.value, m.unit) for step in result.steps for m in step.measurements}
    assert found["FAN: frequency"] == (200, "Hz") and found["FAN: duty cycle"] == (30, "%")


@pytest.mark.parametrize(
    ("defect", "reason"),
    [
        ("stuck-input", "Door_Switch: is 0"),
        ("wrong-adc", "Temperature_Raw: is 2250"),
        ("wrong-pwm-input", "Wheel_Frequency: is 220"),
        ("dead-output", "LOW_BEAM: is 0"),
        ("wrong-pwm-frequency", "FAN: is 100 Hz with 30 % after 200 ms, expected 200.0 Hz ± 5"),
    ],
)
def test_defects_of_the_pins_are_found(bench, defect, reason):
    _, result = _run(bench, PINS, defect)
    assert result.verdict == "failed" and reason in result.reason


def test_a_pwm_signal_that_stands_still(bench):
    _, result = _run(bench, "      - io.pwm_expect: {line: FAN, duty: 30}\n")
    assert result.reason == "FAN: is without any edge, expected duty cycle 30.0 % ± 2"


@pytest.mark.parametrize(
    ("step", "status", "reason"),
    [
        ("io.set: {line: FAN, active: true}", "not set up", "FAN is a pwm-input on this bench"),
        ("io.set: {line: TEMPERATURE, active: true}", "not set up", "analog-output"),
        ("io.set: {line: TEMPERATURE, active: false}", "ready", ""),
        ("io.expect: {line: DOOR_SWITCH, equals: 1}", "not set up", "digital-output"),
        ("io.pwm: {line: FAN, frequency: 1}", "not set up", "pwm-input"),
        ("io.pwm_expect: {line: WHEEL, duty: 50}", "not set up", "pwm-output"),
        ("io.pwm_expect: {line: NEW, duty: 50}", "not set up", "NEW"),
        ("io.pwm_expect: {line: FAN}", "invalid", "needs frequency, duty or both"),
        ("io.pwm: {line: WHEEL, frequency: 1, duty: 100}", "invalid", "less than 100"),
        ("can.send: {id: 0x1, data: 00 01, fd: true}", "not set up", "has no CAN FD"),
        (
            "can.send: {id: 0x1, data: 00 01 02 03 04 05 06 07 08, fd: false}",
            "invalid",
            "at most 8",
        ),
    ],
)
def test_what_is_wrong_is_seen_before_the_run(bench, step, status, reason):
    bench.tests("tests:\n" + _file(f"      - {step}\n"))
    [planned] = bench.plan()
    assert planned.status == status and reason in planned.reason


# ---- CAN


def test_error_frames(bench, tmp_path):
    errors = "      - can.errors: {time: 300ms}\n"
    _, result = _run(bench, errors)
    assert (result.verdict, result.steps[-1].detail) == ("passed", "0 error frames")
    _, result = _run(bench, errors, "error-frames", output=tmp_path)
    assert result.verdict == "failed" and "Expected at most 0" in result.reason
    assert result.evidence["errors"]["body"] > 0  # so that people think of the cable too


@pytest.mark.parametrize("data_bitrate", [None, 2_000_000])
def test_can_fd_uses_the_fast_bit_rate_if_there_is_one(bench, data_bitrate):
    """Without the switch, each frame would take the slow one, and the bus load is too high."""
    bus = bench.bench_data["buses"]["body"]
    bus |= {"fd": True} | ({"data_bitrate": data_bitrate} if data_bitrate else {})
    bench.tests("tests: []")
    project, config, _ = bench.load()
    found = {}

    def keep(message):
        found.setdefault(message.arbitration_id, message)

    with Bench(config, project) as used:
        listener = can.Bus(interface="virtual", channel="tests")
        notifier = can.Notifier(listener, [keep])
        channel = used.buses["body"]
        channel.send(0x123, bytes(16))
        channel.send(0x124, bytes(8), fd=False)
        try:
            used.uds.request(bytes.fromhex("3E 00"), timeout=0.05)
        except Exception:
            pass  # the ECU is off. Only the request counts
        end = time.monotonic() + 2
        while len(found) < 3 and time.monotonic() < end:
            time.sleep(0.01)
        notifier.stop()
        listener.shutdown()
    fast = data_bitrate is not None
    assert (found[0x123].is_fd, found[0x123].bitrate_switch) == (True, fast)
    assert (found[0x124].is_fd, found[0x124].bitrate_switch) == (False, False)
    assert (found[0x7A0].is_fd, found[0x7A0].bitrate_switch) == (True, fast)


def test_a_data_bit_rate_needs_can_fd(bench):
    from ecu_smoke.errors import SpecError

    bench.bench_data["buses"]["body"]["data_bitrate"] = 2_000_000
    bench.tests("tests: []")
    with pytest.raises(SpecError, match="data_bitrate needs fd"):
        bench.load()
