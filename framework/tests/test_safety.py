"""What the bench does when nobody looks: too much current, lost devices, rules for lines"""

import time

import pytest
import yaml

from ecu_smoke.bench import Bench
from ecu_smoke.cli import main
from ecu_smoke.errors import BenchError, SpecError

WAIT = "tests: [{id: A-001, title: t, steps: [power.on, {wait: 1s}], teardown: [power.off]}, "
WAIT += "{id: A-002, title: after it, steps: [power.on, {wait: 1ms}]}]"


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr("ecu_smoke.bench.PAUSE", 0.0)


def _guarded(files, **rules):
    files.bench_data["rails"]["KL30"] |= {"trip_current": 2.8, "trip_time": "60ms"}
    files.bench_data["safety"] = {"period": "20ms"} | rules


def _run(files, tmp_path, prepare=lambda bench: None, listener=None):
    """As `files.run`, with the bench in the hand of the test"""
    from ecu_smoke.engine.plan import Planner
    from ecu_smoke.engine.runner import Runner

    project, config, tests = files.load()
    bench = Bench(config, project, tmp_path / "output")
    prepare(bench)
    runner = Runner(bench, tests, listener=listener and (lambda *event: listener(bench, *event)))
    return bench, runner.run(Planner(tests, project).plan(config))


# ---- Supervision


def test_too_much_current_switches_the_ecu_off_for_the_rest_of_the_run(files, tmp_path):
    _guarded(files)
    files.tests(WAIT)
    bench, result = _run(files, tmp_path, lambda b: b.break_simulation(["overload"]))
    first, second = result.tests
    assert (result.verdict, first.verdict, second.verdict) == ("failed", "failed", "not run")
    assert "KL30 took 2.95 A for 0.06 s, at most 2.8 A are allowed" in first.reason
    assert first.reason == second.reason and not first.warnings and first.duration < 0.9
    assert bench.simulation.ecu.voltage == 0 and not result.unsafe
    voltage, current = result.supply
    assert (voltage.value, voltage.verdict) == (13.5, "info")
    assert (current.value, current.high, current.verdict) == (2.95, 2.8, "failed")
    lines = (tmp_path / "output/supply.csv").read_text("utf-8-sig").splitlines()
    assert lines[0] == "time in s,rail,voltage in V,current in A"
    assert any(line.endswith(",KL30,13.5,2.95") for line in lines)
    with pytest.raises(BenchError, match="KL30 stays off"):
        bench.power_on()


def test_normal_current_and_a_short_peak_change_nothing(files, tmp_path):
    _guarded(files)
    files.bench_data["rails"]["KL30"]["trip_time"] = "10s"
    files.tests(WAIT)
    _, result = _run(files, tmp_path, lambda b: b.break_simulation(["overload"]))
    assert result.verdict == "passed"
    assert [m.verdict for m in result.supply] == ["info", "passed"]  # high, but not for long


def test_a_limit_for_the_current_is_enough_for_a_supervision(files):
    files.bench_data["rails"]["KL30"]["trip_current"] = 2
    _, config, _ = files.load()
    assert config.supervised.period == 0.5
    del files.bench_data["rails"]["KL30"]["trip_current"]
    assert files.load()[1].supervised is None


def test_a_trip_between_two_tests_is_never_a_passed_run(files, tmp_path):
    _guarded(files)
    files.tests("tests: [{id: A-001, title: t, steps: [{wait: 1ms}]}]")

    def trip(bench, kind, data):
        if kind == "test_finished":
            bench.trip("KL30 took too much")

    _, result = _run(files, tmp_path, listener=trip)
    assert (result.tests[0].verdict, result.verdict) == ("passed", "error")
    assert result.problem == "KL30 took too much"


# ---- Lines


def test_lines_that_must_not_be_active_together(files):
    rule = {"lines": ["CANH_CANL_SHORT", "WAKEUP"], "reason": "short circuit of the battery"}
    _guarded(files, never_together=[rule])
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        short, wake = bench.io("CANH_CANL_SHORT"), bench.io("WAKEUP")
        short.set("CANH_CANL_SHORT", True)
        with pytest.raises(SpecError, match="together with CANH_CANL_SHORT: short circuit"):
            wake.set("WAKEUP", True)
        time.sleep(0.05)
        assert bench.simulation.ecu.shorted and not bench.simulation.ecu.wake_line
        short.set("CANH_CANL_SHORT", False)
        wake.set("WAKEUP", True)
        bench.recover()  # asks a relay that works, and does not switch it
        time.sleep(0.05)
        assert bench.simulation.ecu.wake_line
        wake.safe_state()
        short.set("CANH_CANL_SHORT", True)


def test_a_line_that_is_active_for_too_long_is_released(files, tmp_path):
    _guarded(files, max_active={"WAKEUP": "60ms"})
    files.tests(
        "tests:\n- id: A-001\n  title: t\n  steps:\n"
        "  - io.set: {line: WAKEUP, active: true}\n  - wait: 1s\n"
        "- id: A-002\n  title: short enough\n  steps:\n"
        "  - io.set: {line: WAKEUP, active: true}\n  - wait: 1ms\n"
    )
    bench, result = _run(files, tmp_path)
    first, second = result.tests
    assert (first.verdict, second.verdict) == ("error", "passed")
    assert "WAKEUP was active for longer than 0.06 s, so the bench has released" in first.reason
    assert not bench.simulation.ecu.wake_line


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"safety": {"max_active": {"HORN": "1s"}}}, "there is no line HORN"),
        ({"safety": {"never_together": [{"lines": ["WAKEUP"], "reason": "x"}]}}, "at least 2"),
        (
            {"rails": {"KL30": {"device": "dp832", "channel": 1, "voltage": 12, "current": 3,
                                "max_voltage": 16, "trip_current": 3}}},
            "trip_current must be lower than current",
        ),
    ],
)  # fmt: skip
def test_wrong_rules_are_found_before_the_run(files, change, message):
    files.bench_data |= change
    with pytest.raises(SpecError, match=message):
        files.load()


def test_a_line_with_the_same_name_on_two_devices(files):
    files.bench_data["devices"]["more"] = files.bench_data["devices"]["relays"]
    with pytest.raises(SpecError, match="line CANH_CANL_SHORT is there twice: more and relays"):
        files.load()


# ---- Lost devices


def _cut(name, attribute, test="A-001"):
    def listener(bench, kind, data):
        if kind == "test_started" and data["test"] == test:
            getattr(bench.devices[name], attribute).close()

    return listener


def test_a_supply_that_was_lost_is_connected_again(files, tmp_path, quick):
    files.tests(WAIT)
    _, result = _run(files, tmp_path, listener=_cut("dp832", "_visa"))
    first, second = result.tests
    assert (first.verdict, second.verdict) == ("error", "passed"), second.reason
    assert "dp832 was lost and is connected again" in first.warnings
    assert not result.unsafe and not result.problem


def test_a_relay_module_that_was_lost_is_connected_again(files, tmp_path, quick):
    steps = [{"io.set": {"line": "WAKEUP", "active": True}}]
    tests = [{"id": name, "title": name, "steps": steps} for name in ("A-001", "A-002")]
    files.tests(yaml.safe_dump({"tests": tests}))
    _, result = _run(files, tmp_path, listener=_cut("relays", "_serial"))
    assert [t.verdict for t in result.tests] == ["error", "passed"]
    assert "relays was lost and is connected again" in result.tests[0].warnings


def test_without_its_supply_the_run_ends_and_says_that_the_ecu_may_be_on(files, tmp_path, quick):
    files.tests(WAIT)

    def lose(bench, kind, data):
        if kind == "step" and data["text"].startswith("Switch on"):
            supply = bench.devices["dp832"]
            supply._visa.close()
            supply.config.address = "TCPIP::127.0.0.1::9::SOCKET"

    bench, result = _run(files, tmp_path, listener=lose)
    first, second = result.tests
    # The steps of the test were fine, but it cannot switch the ECU off at its end.
    assert (first.verdict, second.verdict) == ("error", "not run"), first.reason
    assert "the power supply dp832 is lost" in second.reason
    assert "dp832 may still be on (KL30)" in result.unsafe
    assert bench.simulation.ecu.voltage == 13.5  # it really is
    from ecu_smoke.report import write

    page = write(result, tmp_path / "output").read_text("utf-8")
    assert "Not safe." in page and "may still be on (KL30)" in page


def test_an_answer_that_belongs_to_the_question_before_is_noticed(files):
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        bench.devices["dp832"]._visa.write(":MEAS:VOLT? CH1")  # nobody reads its answer
        notes, lost = bench.recover()
        assert notes == ["dp832 was lost and is connected again"] and not lost
        assert bench.devices["dp832"].identify().startswith("RIGOL")


# ---- Self-test


def _check(files, capsys, *more):
    files.load()
    arguments = ["-p", str(files.folder / "project.yaml"), "-b", str(files.folder / "bench.yaml")]
    code = main([*more, *arguments])
    return code, "".join(capsys.readouterr())


def test_self_test_of_the_bench(files, capsys):
    output = str(files.folder / "check")
    files.tests("tests: [{id: A-001, title: t, steps: [{wait: 1ms}]}]")
    command = ["check", "--self-test", "-o", output]
    code, text = _check(files, capsys, *command)
    assert code == 2 and "bench simulation has no `self_test`" in text
    files.bench_data["self_test"] = [
        "power.on",
        {"power.expect": {"rail": "KL30", "quantity": "voltage", "min": 13.3, "max": 13.7}},
    ]
    code, text = _check(files, capsys, *command)
    assert code == 0 and "passed      BENCH-001  The bench simulation works" in text
    files.bench_data["self_test"][1]["power.expect"]["max"] = 13.4
    code, text = _check(files, capsys, *command)
    assert code == 1 and "failed      BENCH-001" in text


@pytest.mark.parametrize(
    ("step", "message"),
    [
        ({"power.onn": None}, "there is no step power.onn"),
        ({"io.set": {"line": "HORN", "active": True}}, "the bench has no line:HORN"),
    ],
)
def test_a_wrong_self_test_is_found_without_the_bench(files, capsys, step, message):
    files.tests("tests: [{id: A-001, title: t, steps: [{wait: 1ms}]}]")
    files.bench_data["self_test"] = [step]
    for command in (["validate"], ["check", "--self-test"]):
        code, text = _check(files, capsys, *command)
        assert code == 2 and "invalid     BENCH-001: " in text and message in text


# ---- Profiles


def _profile(points, **more):
    step = {"power.profile": {"rail": "KL30", "points": points} | more}
    test = {"id": "A-001", "title": "t", "steps": ["power.on", step]}
    return yaml.safe_dump({"tests": [test]})


def test_profile_sends_each_point_in_time(files, tmp_path):
    points = [["0s", 13.5], ["0s", 7], ["20ms", 7], ["120ms", 9], ["140ms", 13.5]]
    files.tests(_profile(points))
    seen = []

    def watch(bench):
        real = bench.set_voltage
        bench.set_voltage = lambda rail, v: (seen.append((time.monotonic(), v)), real(rail, v))

    _, result = _run(files, tmp_path, watch)
    (test,) = result.tests
    assert test.verdict == "passed", test.reason
    values = [v for _, v in seen][1:]  # without that of power.on
    assert values[:3] == [13.5, 7, 7] and values[-2:] == [13.5, 13.5]  # the last one is the undo
    assert 9 in values and any(7 < v < 9 for v in values)
    assert 0.12 < seen[-2][0] - seen[1][0] < 0.5
    (late,) = test.steps[1].measurements
    assert (late.name, late.high, late.verdict) == ("latest point", 100, "passed")


def test_a_supply_that_is_too_slow_for_a_profile_is_an_error(files, tmp_path):
    files.tests(_profile([["0s", 13.5], ["10ms", 7], ["20ms", 13.5]], max_delay="5ms"))

    def slow(bench):
        real = bench.set_voltage
        bench.set_voltage = lambda *a: (time.sleep(0.03), real(*a))

    _, result = _run(files, tmp_path, slow)
    assert (
        result.verdict == "error" and "the ECU has seen another profile" in result.tests[0].reason
    )


@pytest.mark.parametrize(
    ("points", "status", "message"),
    [
        ([["0s", 12], ["1s", 5]], "not set up", "goes only from 6 to 16 V"),
        ([["1s", 12], ["2s", 9]], "invalid", "must start at 0s"),
        ([["0s", 12], ["2s", 9], ["1s", 12]], "invalid", "in the order of their time"),
        ([["0s", 12]], "invalid", "at least 2"),
    ],
)
def test_wrong_profiles_are_found_before_the_run(files, points, status, message):
    files.tests(_profile(points))
    (planned,) = files.plan()
    assert planned.status == status and message in planned.reason


def test_a_short_restart_during_a_profile_is_found(files, tmp_path):
    points = [["0s", 13.5], ["0s", 7], ["200ms", 7], ["200ms", 13.5], ["700ms", 13.5]]
    plan = yaml.safe_load(_profile(points))
    (test,) = plan["tests"]
    test["setup"], test["steps"] = (
        [
            {"can.restbus": "start"},
            "power.on",
            {"can.expect": {"message": "BodyStatus", "within": "1s"}},
        ],
        [
            test["steps"][1],
            {"can.expect": {"message": "BodyStatus", "within": "300ms"}},  # sees nothing
            {"can.gap": {"message": "BodyStatus", "max": "250ms"}},
        ],
    )
    files.tests(yaml.safe_dump(plan))
    _, good = _run(files, tmp_path)
    assert good.verdict == "passed", good.tests[0].reason
    _, bad = _run(files, tmp_path, lambda b: b.break_simulation(["weak-at-low-voltage"]))
    assert bad.verdict == "failed" and "BodyStatus was missing for" in bad.tests[0].reason


def test_off_and_on_again_is_a_new_start(files, tmp_path):
    files.tests(
        "tests:\n- id: A-001\n  title: t\n  steps:\n  - power.on\n  - wait: 50ms\n"
        "  - t32.write: {variable: Test_Motor_Current, value: 7}\n  - power.off\n  - power.on\n"
        "  - wait: 50ms\n  - t32.expect: {variable: Test_Motor_Current, equals: 2}\n"
    )
    _, result = _run(files, tmp_path)
    (test,) = result.tests
    assert test.verdict == "passed", test.reason
    assert test.steps[4].duration >= 0.2


def test_the_simulated_ecu_notices_a_very_short_loss_of_its_supply(files):
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        bench.power_on()
        time.sleep(0.05)
        ecu = bench.simulation.ecu
        with ecu.lock:  # between two looks of the ECU
            ecu.supply(0)
            ecu.supply(13.5)
            assert not ecu.running
        time.sleep(0.05)
        assert ecu.running
