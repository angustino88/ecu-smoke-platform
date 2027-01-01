import sys
import threading
import time

import can
import pytest

from ecu_smoke.bench import Bench
from ecu_smoke.drivers.command import run_command
from ecu_smoke.errors import BenchError, CheckFailed, SpecError
from ecu_smoke.report import write

START = """
  - can.restbus: start
  - power.cycle:
  - can.expect: {message: BodyStatus, within: "${start}", since: power_on}
"""


def _suite(files, steps, more=""):
    files.tests(
        f"blocks:\n  start:\n    steps:{START.replace(chr(10), chr(10) + '    ')}\n", "b.yaml"
    )
    files.tests(f"tests:\n- id: A-001\n  title: t\n  steps:\n  - use: start\n{steps}{more}")


def test_a_run_with_report_and_bus_log(files, tmp_path):
    _suite(
        files,
        "  - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}\n"
        "  - t32.expect: {variable: Vehicle_Speed, equals: 50, within: 300ms}\n"
        "  - uds.read: {did: 0xF195, text_equals: '${build.sw_version}'}\n"
        "  - power.expect: {rail: KL30, quantity: voltage, min: 13, max: 14}\n",
    )
    events = []
    result = files.run(listener=lambda kind, data: events.append(kind), output=tmp_path)
    assert result.verdict == "passed", result.tests[0].reason
    assert result.simulated
    assert events[0] == "test_started" and events[-1] == "test_finished"
    assert "RIGOL TECHNOLOGIES,DP832" in result.devices["dp832"]
    assert "simulated ECU" in write(result, tmp_path).read_text()
    ids = {m.arbitration_id for m in can.BLFReader(tmp_path / "body.blf")}
    assert {0x200, 0x300, 0x7A0, 0x7A8} <= ids  # both directions


def test_everything_is_put_back_after_a_failed_test(files):
    _suite(
        files,
        "  - t32.write: {variable: Test_Lamp_Left, value: 0}\n"
        "  - can.message: {message: VehicleSpeed, action: stop}\n"
        "  - io.set: {line: WAKEUP, active: true}\n"
        "  - t32.expect: {variable: Low_Beam, equals: 1, within: 50ms}\n",
        "- id: A-002\n  title: t\n  steps:\n"
        "  - t32.expect: {variable: Test_Lamp_Left, equals: 1}\n"
        "  - t32.expect: {variable: Vehicle_Speed, equals: 0}\n",
    )
    result = files.run()
    first, second = result.tests
    assert (first.verdict, second.verdict) == ("failed", "passed")
    assert "Low_Beam: is 0 after 50 ms, expected 1" in first.reason
    assert first.warnings == []
    assert not files.bench.simulation.ecu.wake_line
    assert files.bench.simulation.ecu.voltage == 0


def test_teardown_runs_after_an_error_and_a_gate_stops_the_rest(files):
    files.tests("name: x\nversion: 1.0.0\ngate: BASE", "set.yaml")
    files.tests(
        "tests:\n"
        "- {id: A-001, title: t, steps: [{wait: 1ms}]}\n"
        "- {id: BASE-001, title: t, steps: [{t32.expect: {variable: Nothing, equals: 1}}],"
        " teardown: [{power.on: }]}"
    )
    base, other = files.run().tests
    assert (base.id, base.verdict, base.steps[-1].name) == ("BASE-001", "error", "power.on")
    assert (other.verdict, other.reason) == (
        "not run",
        "BASE-001 has error, so the rest was not started",
    )


def test_cancel(files):
    files.tests(
        "tests:\n- {id: A-001, title: t, steps: [{wait: 1min}]}\n"
        "- {id: A-002, title: t, steps: [{wait: 1min}]}"
    )
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    start = time.monotonic()
    result = files.run(cancel)
    assert [t.verdict for t in result.tests] == ["canceled", "canceled"]
    assert result.verdict == "canceled"
    assert time.monotonic() - start < 5


def test_time_limit_of_a_test(files):
    files.tests("tests: [{id: A-001, title: t, timeout: 100ms, steps: [{wait: 1min}]}]")
    test = files.run().tests[0]
    assert (test.verdict, test.reason) == ("error", "the test takes longer than 100 ms")


def test_a_bench_that_does_not_answer_is_an_error_of_the_bench(files):
    files.bench_data["devices"]["dp832"]["address"] = "TCPIP::127.0.0.1::9::SOCKET"
    files.tests("tests: [{id: A-001, title: t, steps: [{wait: 1ms}]}]")
    result = files.run()
    assert (result.verdict, result.tests[0].verdict) == ("error", "not run")
    assert "dp832" in result.problem


def test_a_plain_exception_of_the_visa_library_names_the_device(files, monkeypatch):
    def fail(*_, **__):
        raise Exception("could not connect: -1073807339")

    monkeypatch.setattr("pyvisa.ResourceManager.open_resource", fail)
    files.tests("tests: [{id: A-001, title: t, steps: [{wait: 1ms}]}]")
    result = files.run()
    assert (result.verdict, result.tests[0].verdict) == ("error", "not run")
    assert "dp832" in result.problem


def test_a_dead_can_interface_does_not_blame_the_ecu(files):
    _suite(files, "  - can.expect: {message: BodyStatus, within: 1s}\n")
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        channel = bench.can()
        channel.notifier.exception = OSError("USB cable")
        with pytest.raises(BenchError, match="stopped receiving"):
            channel.wait_for_frame("BodyStatus", 0, 0.1)
        bench.repair()
        channel.wait_for_frame("BodyStatus", 0, 0.1)


@pytest.fixture
def bench(files):
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        yield bench


def test_voltage_outside_the_limits_is_never_sent(bench):
    with pytest.raises(SpecError, match="135 V is outside"):
        bench.set_voltage("KL30", 135)
    assert bench.simulation.ecu.voltage == 0


def test_a_wrong_scpi_command_is_noticed(bench):
    supply = bench.devices["dp832"]
    with pytest.raises(BenchError, match="Undefined header"):
        supply._do(":OUTPT CH1,ON")
    with pytest.raises(SpecError, match="at most 5 V"):
        supply.set_output(3, 12, 1)


def test_scripts_can_use_the_bench_without_test_files(bench):
    bench.can().restbus.start()
    bench.power_on()
    assert bench.can().wait_for_frame("BodyStatus", 0, 1)
    assert bench.uds.request(bytes.fromhex("3E 00")).data == b"\x7e\x00"
    assert bench.debugger.read("Supply_Voltage") == 13.5


def test_command_and_its_children_end_with_the_time_limit(tmp_path):
    marker = tmp_path / "alive"
    child = f"import time, pathlib; time.sleep(1); pathlib.Path({str(marker)!r}).touch()"
    parent = (
        "import subprocess, sys, time;"
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); print('started', flush=True);"
        "time.sleep(60)"
    )
    with pytest.raises(BenchError, match="did not end within 0.5 s. Output: started"):
        run_command([sys.executable, "-c", parent], 0.5)
    time.sleep(1)
    assert not marker.exists()
    assert run_command([sys.executable, "-c", "raise SystemExit(3)"], 10) == (3, "")


def test_a_recording_sees_what_happens_between_two_steps(files):
    _suite(
        files,
        "  - t32.record: {variables: [Vehicle_Speed, Low_Beam], period: 5ms}\n"
        "  - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}\n"
        "  - wait: 200ms\n"
        "  - can.signal: {message: VehicleSpeed, signal: Speed, value: 0}\n"
        "  - t32.expect: {variable: Vehicle_Speed, equals: 0, within: 300ms}\n"
        "  - t32.recorded: {variable: Vehicle_Speed, min: 0, max: 50, reaches: 50}\n"
        "  - t32.recorded: {variable: Low_Beam, max: 0}\n",
        "- id: A-002\n  title: too high\n  steps:\n"
        "  - t32.record: {variables: [Vehicle_Speed]}\n"
        "  - can.signal: {message: VehicleSpeed, signal: Speed, value: 50}\n"
        "  - wait: 100ms\n"
        "  - t32.recorded: {variable: Vehicle_Speed, max: 40}\n"
        "- id: A-003\n  title: never there\n  steps:\n"
        "  - t32.record: {variables: [Low_Beam]}\n"
        "  - wait: 30ms\n"
        "  - t32.recorded: {variable: Low_Beam, reaches: 1}\n"
        "- id: A-004\n  title: another one\n  steps:\n"
        "  - t32.record: {variables: [Low_Beam]}\n"
        "  - wait: 30ms\n"
        "  - t32.recorded: {variable: Door_State, max: 1}\n"
        "- id: A-005\n  title: without a start\n  steps:\n"
        "  - t32.recorded: {variable: Low_Beam, max: 1}\n"
        "- id: A-006\n  title: ends with the test\n  steps:\n"
        "  - t32.record: {variables: [Low_Beam]}\n"
        "- id: A-007\n  title: so a new one can start, and goes on after a power cycle\n  steps:\n"
        "  - t32.record: {variables: [Supply_Voltage]}\n"
        "  - use: start\n"
        "  - t32.recorded: {variable: Supply_Voltage, reaches: 13.5}\n",
    )
    result = files.run()
    tests = {test.id: test for test in result.tests}
    assert [t.verdict for t in result.tests] == [
        "passed", "failed", "failed", "error", "error", "passed", "passed",
    ], [t.reason for t in result.tests]  # fmt: skip
    (speed,) = [
        m
        for s in tests["A-001"].steps
        for m in s.measurements
        if m.name.endswith("recorded") and m.name.startswith("Vehicle_Speed")
    ]
    assert (speed.value, speed.verdict) == (50, "passed") and len(speed.samples) >= 3
    assert "Vehicle_Speed is 50 after" in tests["A-002"].reason
    assert "expected at most 40" in tests["A-002"].reason
    assert "Low_Beam is never 1, only 0 to 0" in tests["A-003"].reason
    assert "Door_State was not recorded, but Low_Beam" in tests["A-004"].reason
    assert "not recorded, but nothing" in tests["A-005"].reason


def test_a_recording_needs_limits_and_a_possible_period(files):
    for step, problem in (
        ("t32.recorded: {variable: Low_Beam}", "needs min, max or reaches"),
        ("t32.record: {variables: [Low_Beam], period: 1ms}", "greater than or equal to 0.005"),
        ("t32.record: {variables: [Low_Beam, Low_Beam]}", "each variable only once"),
    ):
        files.tests(f"tests:\n- {{id: A-001, title: t, steps: [{{{step}}}]}}")
        (planned,) = files.plan()
        assert planned.status == "invalid" and problem in planned.reason


def test_a_recorded_value_that_is_not_a_number_is_never_within_limits():
    from types import SimpleNamespace

    from ecu_smoke.steps.t32 import T32Recorded

    samples = {"Speed": [(0.0, 1.0), (0.01, float("nan")), (0.02, 1.0)]}
    ctx = SimpleNamespace(recorded=samples, measure=lambda *_: None)
    with pytest.raises(CheckFailed, match="Speed is nan after 10 ms"):
        T32Recorded(variable="Speed", max=5).run(ctx)
