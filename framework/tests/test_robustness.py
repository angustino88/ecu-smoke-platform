"""Slow changes of the supply, bus load and messages that nobody knows"""

import can
import pytest

from ecu_smoke.bench import Bench
from ecu_smoke.can import load
from ecu_smoke.engine.plan import Planner
from ecu_smoke.engine.runner import Runner

RAMP = """
tests:
  - id: A-001
    title: Drops slowly and comes back
    steps:
      - can.restbus: start
      - power.on
      - can.expect: {message: BodyStatus, within: 1s, since: power_on}
      - power.ramp: {rail: KL30, to: 2, time: 300ms}
      - can.silent: {within: 100ms, holds: 200ms}
      - power.ramp: {rail: KL30, time: 300ms}
      - can.expect: {message: BodyStatus, within: 1s, since: power_on}
      - power.expect: {rail: KL30, quantity: voltage, equals: 13.5, tolerance: 0.1}
"""
WATCH = """
tests:
  - id: A-001
    title: Watches the bus
    steps:
      - can.restbus: start
      - power.on
      - can.expect: {message: BodyStatus, within: 1s, since: power_on}
      - can.load: {max: 10, time: 400ms}
      - can.unknown: {time: 300ms}
"""


def run(files, *defects):
    project, config, tests = files.load()
    bench = Bench(config, project)
    bench.break_simulation(list(defects))
    [result] = Runner(bench, tests, None).run(Planner(tests, project).plan(config)).tests
    return result


def test_supply_that_drops_slowly(files):
    files.tests(RAMP)
    files.bench_data["rails"]["KL30"]["min_voltage"] = 0
    result = run(files)
    assert (result.verdict, result.reason) == ("passed", "")
    assert "from 13.5 V to 2 V in 0." in result.steps[3].detail
    result = run(files, "hangs-after-slow-drop")
    assert result.verdict == "failed" and "no BodyStatus within 1 s" in result.reason


@pytest.mark.parametrize(
    "step", ["power.ramp: {rail: KL30, to: 2, time: 1s}", "power.set: {rail: KL30, voltage: 2}"]
)
def test_a_voltage_outside_of_the_bench_is_found_before_the_run(files, step):
    block = "blocks:\n  low: {description: Low, steps: [{" + step + "}]}\n"
    files.tests(block + "tests:\n  - {id: A-001, title: Low, steps: [{use: low}]}")
    [planned] = files.plan()
    assert planned.status == "not set up"
    assert planned.reason == "KL30 of the bench goes only from 6 to 16 V"


def test_bus_load_and_unknown_messages(files):
    files.tests(WATCH)
    result = run(files)
    assert (result.verdict, result.reason) == ("passed", "")
    whole, own = result.steps[3].measurements
    assert (whole.name, whole.unit, whole.high) == ("body: bus load", "%", 10)
    assert 0 < own.value < whole.value < 10
    assert result.steps[4].detail == "2 IDs, all of them are known"

    result = run(files, "floods-bus")
    assert "by the ECU. Expected at most 10 %" in result.reason
    result = run(files, "sends-unknown")
    assert result.reason == "the ECU sends 0x6F0, which is not in the database"
    files.tests(WATCH.replace("{time: 300ms}", "{time: 300ms, allowed: [0x6F0]}"))
    assert run(files, "sends-unknown").verdict == "passed"


def test_length_of_a_classic_frame():
    # 8 bytes: 111 bits with an 11-bit ID and 131 with a 29-bit ID, and the pause after them
    for extended, shortest, most in ((False, 111, 24), (True, 131, 29)):
        for data in (bytes(8), b"\x55" * 8, b"\xff" * 8, bytes(range(8))):
            assert shortest <= load.classic_bits(0x2AA, data, extended) <= shortest + most
    assert load._stuffed([0] * 5) == 1
    assert load._stuffed([0] * 5 + [1] * 4) == 2  # the stuff bit counts for the next five
    assert load._stuffed([0, 1] * 20) == 0
    assert load.classic_bits(0x100, b"", remote=True) < load.classic_bits(0x100, b"\x01")


def test_a_fast_frame_is_shorter():
    message = can.Message(arbitration_id=0x100, data=b"\x5a" * 64, is_fd=True, is_extended_id=False)
    message.bitrate_switch = False
    slow = load.seconds(message, 500_000, 2_000_000)
    message.bitrate_switch = True
    assert load.seconds(message, 500_000, 2_000_000) < slow / 2.5
    normal, fast = load.fd_bits(0x100, b"\x5a" * 64)
    # Start to the switch, and acknowledge, end and pause. Then ESI, length, data and CRC of 21 bits
    assert 17 + 12 <= normal <= 17 + 12 + 3
    assert fast >= 5 + 512 + 4 + 21 + 7 + 1
