"""All UDS steps against the simulated ECU: what they send, accept and refuse"""

import pytest

KEY = "def key(seed, level):\n    return bytes(b ^ 0x5A for b in seed)\n"


@pytest.fixture
def ecu(files):
    """Runs steps after the start of the ECU and gives the result of the one test."""
    data = files.project_data
    data["uds"] |= {"functional_id": "0x7DF", "keep_alive": "300ms"}
    data["uds"]["security"] = {"python": "key.py:key"}
    data["writable"] |= {"identifiers": [0x0110, 0x0301], "routines": [0x0203]}
    (files.folder / "key.py").write_text(KEY)

    def run(steps: str):
        files.tests(
            "tests:\n- id: A-001\n  title: t\n  steps:\n"
            "  - can.restbus: start\n  - power.cycle:\n"
            '  - can.expect: {message: BodyStatus, within: "${start}", since: power_on}\n' + steps
        )
        (test,) = files.run().tests
        return test

    return run


def test_sessions_security_and_identifiers(ecu):
    test = ecu("""
  - uds.session: extended
  - uds.read: {did: 0xF186, equals: "03"}
  - uds.write: {did: 0x0110, data: 00 2A, code: 0x33}
  - uds.unlock: {level: 1, key: wrong, code: 0x35}
  - uds.unlock: 1
  - uds.unlock: 1
  - uds.read: {did: 0x0110, length: 2, save: before}
  - uds.write: {did: 0x0110, data: 00 2A}
  - uds.read: {did: 0x0110, equals: 00 2A}
  - uds.write: {did: 0x0110, data: "${saved.before}"}
  - uds.read: {did: 0xFEED, code: 0x31}
  - uds.routine: {routine: 0x0203, result: "00"}
  - uds.io: {did: 0x0301, action: adjust, data: "01"}
  - t32.expect: {variable: Low_Beam, equals: 1, within: 200ms}
  - uds.io: {did: 0x0301, action: release}
  - t32.expect: {variable: Low_Beam, equals: 0, within: 200ms}
  - uds.reset: hard
  - can.expect: {message: BodyStatus, within: 1s}
  - uds.read: {did: 0xF186, equals: "01"}
""")
    assert test.verdict == "passed", test.reason
    again = [s for s in test.steps if s.name == "uds.unlock"][-1]
    assert again.detail == "already unlocked"


def test_raw_requests(ecu):
    test = ecu("""
  - uds.raw: {request: 22 F1 95, starts_with: 62 F1 95, max_time: 100ms, save: version}
  - uds.raw: {request: 22 F1, code: 0x13}
  - uds.raw: {request: 3E 80, silent: true}
  - uds.raw: {request: 3E 00, functional: true, starts_with: 7E 00}
  - uds.raw: {request: BA 00, functional: true, silent: true}
""")
    assert test.verdict == "passed", test.reason
    raw = next(s for s in test.steps if s.name == "uds.raw")
    (time,) = raw.measurements
    assert (time.name, time.unit, time.high) == ("Response time of 22 F1 95", "ms", 100)
    assert 0 < time.value < 100


def test_fault_memory(ecu):
    fault = "{t32.write: {variable: Test_Motor_Current, value: 25}}"
    test = ecu(f"""
  - uds.clear_dtc:
  - uds.no_dtc: {{}}
  - {fault}
  - uds.dtc: {{dtc: 0x9A0113, set: [test_failed], not_set: [confirmed], within: 1s}}
  - can.restbus: start
  - power.cycle:
  - can.expect: {{message: BodyStatus, within: 1s, since: power_on}}
  - {fault}
  - uds.dtc: {{dtc: 0x9A0113, set: [test_failed, confirmed], within: 1s}}
  - uds.freeze_frame:
      dtc: 0x9A0113
      values:
      - {{did: 0x0101, length: 2, equals: 00 19}}
      - {{did: 0x0102, length: 2, min: 12, max: 15}}
""")
    assert test.verdict == "passed", test.reason


@pytest.mark.parametrize(
    "step, reason",
    [
        ("uds.read: {did: 0xF195, text_equals: 9.9.9}", "1.4.2"),
        ("uds.read: {did: 0xF190, length: 16}", "17"),
        ("uds.read: {did: 0xF195, code: 0x31}", "0x31"),
        ("uds.read: 0xFEED", "0x31"),
        ("uds.raw: {request: 3E 00, silent: true}", "expected no answer"),
        ("uds.raw: {request: 22 F1 95, max_time: 0ms}", "the first answer took"),
        ("uds.raw: {request: 22 F1 95, starts_with: 62 F1 96}", "was answered with"),
        ("uds.freeze_frame: {dtc: 0x9B0111, values: [{did: 0x0101, length: 2}]}", "freeze frame"),
        ("uds.dtc: {dtc: 0x9A0113, set: [confirmed]}", "0x9A0113"),
    ],
)
def test_wrong_answers_are_found(ecu, step, reason):
    test = ecu(f"  - {step}\n")
    assert test.verdict == "failed"
    assert reason in test.reason
