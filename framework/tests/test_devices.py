"""Drivers of real devices with a stand-in for the library of the manufacturer, and flashing"""

import socket
import subprocess
import sys
import time
import types

import pytest

from ecu_smoke.bench import Bench
from ecu_smoke.engine.context import Context
from ecu_smoke.engine.flash import flash
from ecu_smoke.errors import BenchError, NotSetUp, SpecError
from ecu_smoke.spec.models import FlashProfile


def _bench(files, name, settings):
    files.bench_data["devices"][name] = settings
    files.tests("tests: []")
    project, config, _ = files.load()
    return Bench(config, project)


# ---- National Instruments


class NiTask:
    def __init__(self):
        self.value, self.closed, self.kind = 0, False, ""
        names = {"do": "do", "di": "di", "ao": "ao_voltage", "ai": "ai_voltage"}
        for kind, name in names.items():
            add = {f"add_{name}_chan": self._add}
            setattr(self, f"{kind}_channels", types.SimpleNamespace(**add))
        self.co_channels = types.SimpleNamespace(add_co_pulse_chan_freq=self._pulse)
        self.ci_channels = types.SimpleNamespace(add_ci_pulse_chan_freq=self._add)
        self.timing = types.SimpleNamespace(cfg_implicit_timing=lambda sample_mode: None)
        NiTask.last = self

    def _add(self, channel, **_):
        self.kind = channel

    def _pulse(self, channel, freq, duty_cycle):
        self.kind, self.value = channel, (freq, duty_cycle)

    def start(self):
        self.started = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def write(self, value, auto_start):
        self.value = value

    def read(self, timeout=None):
        if timeout is None:
            return self.value
        if isinstance(NiTask.pulses, Exception):
            raise NiTask.pulses
        return NiTask.pulses

    def close(self):
        self.closed = True


@pytest.fixture
def ni(files, monkeypatch):
    usb = types.SimpleNamespace(product_type="USB-6001", serial_num=0x1D2F)
    system = types.SimpleNamespace(local=lambda: types.SimpleNamespace(devices=[usb]))
    library = types.ModuleType("nidaqmx")
    library.Task = NiTask
    library.constants = types.SimpleNamespace(
        AcquisitionType=types.SimpleNamespace(CONTINUOUS="continuous")
    )
    library.errors = types.SimpleNamespace(Error=RuntimeError)
    library.system = types.SimpleNamespace(System=system)
    monkeypatch.setitem(sys.modules, "nidaqmx", library)
    lines = {
        "KL15": {"channel": "Dev1/port0/line0", "type": "digital-output", "active_low": True},
        "LAMP": {"channel": "Dev1/port0/line1", "type": "digital-input"},
        "SENSOR": {"channel": "Dev1/ao0", "type": "analog-output", "safe": 0.5},
        "MEASURE": {"channel": "Dev1/ai0", "type": "analog-input"},
        "CURRENT": {
            "channel": "Dev1/ai1",
            "type": "analog-input",
            "factor": 10,
            "offset": -1,
            "unit": "A",
        },  # fmt: skip
        "SUPPLY": {"channel": "Dev1/ao1", "type": "analog-output", "factor": 4},
        "WHEEL": {"channel": "Dev1/ctr0", "type": "pwm-output", "active_low": True},
        "FAN": {"channel": "Dev1/ctr1", "type": "pwm-input"},
    }
    bench = _bench(files, "ni", {"driver": "ni-daqmx", "lines": lines})
    device = bench.devices["ni"]
    device.connect()
    yield device
    device.close()


def test_ni_lines(ni):
    assert ni.identify() == "NI: USB-6001 1D2F"
    tasks = dict(ni._tasks)
    ni.set("KL15", True)
    assert tasks["KL15"].value is False and ni.get("KL15") is True  # active low
    ni.set("SENSOR", 3.3)
    assert ni.get("SENSOR") == 3.3
    with pytest.raises(SpecError, match="between 0 and 5 V"):
        ni.set("SENSOR", 9)
    with pytest.raises(SpecError, match="is an input"):
        ni.set("LAMP", True)
    ni.safe_state()
    assert (tasks["KL15"].value, tasks["SENSOR"].value) == (True, 0.5)
    ni.close()
    assert all(task.closed for task in tasks.values())


# ---- SSH


class SshChannel:
    def __init__(self, output, code):
        self.output, self.code, self.command = output, code, ""

    def set_combine_stderr(self, _):
        pass

    def exec_command(self, command):
        self.command = command

    def exit_status_ready(self):
        return self.code is not None

    def recv_ready(self):
        return bool(self.output)

    def recv(self, _):
        output, self.output = self.output, b""
        return output

    def recv_exit_status(self):
        return self.code

    def close(self):
        pass


class SshClient:
    channel = (b"done\n", 0)
    uploads: list = []
    set_missing_host_key_policy = load_system_host_keys = close = lambda *_: None

    def connect(self, *arguments, **options):
        if options["password"] != "from the environment":
            raise OSError("access denied")

    def get_transport(self):
        return types.SimpleNamespace(open_session=lambda timeout: SshChannel(*self.channel))

    def open_sftp(self):
        return _Sftp(self.uploads)


class _Sftp:
    def __init__(self, uploads):
        self.uploads = uploads

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def put(self, local, remote):
        self.uploads.append((local, remote))


@pytest.fixture
def ssh(files, monkeypatch):
    library = types.ModuleType("paramiko")
    library.SSHClient, library.SSHException = SshClient, RuntimeError
    library.RejectPolicy = object
    monkeypatch.setitem(sys.modules, "paramiko", library)
    monkeypatch.setenv("FLASH_PC", "from the environment")
    monkeypatch.setattr(SshClient, "uploads", [])
    settings = {"driver": "ssh", "host": "10.0.0.5", "user": "flash"}
    bench = _bench(files, "flash-pc", settings | {"password_variable": "FLASH_PC"})
    bench.devices["flash-pc"].connect()
    return bench


def test_ssh_run_and_time_limit(ssh, monkeypatch):
    host = ssh.devices["flash-pc"]
    assert host.run("flash.sh", 5) == (0, "done\n")
    assert host.identify() == "flash@10.0.0.5: done"
    monkeypatch.setattr(SshClient, "channel", (b"", None))
    with pytest.raises(BenchError, match="did not end within 0.05 s"):
        host.run("sleep 100", 0.05)
    monkeypatch.delenv("FLASH_PC")
    with pytest.raises(BenchError, match="FLASH_PC is not set"):
        host.connect()


def test_flash_over_ssh(ssh, files, monkeypatch, tmp_path):
    build = str(tmp_path / "app.hex")  # absolute, also on Windows
    upload = {"$hex": "/tmp/app.hex"}
    profile = FlashProfile.model_validate(
        {"route": "ssh", "host": "flash-pc", "upload": upload, "command": "flash.sh /tmp/app.hex"}
    )
    context = Context(ssh, {"hex": build})
    assert flash(context, profile) == "exit code 0"
    assert SshClient.uploads == [(build, "/tmp/app.hex")]
    monkeypatch.setattr(SshClient, "channel", (b"no target", 3))
    with pytest.raises(BenchError, match="exit code 3: no target"):
        flash(context, profile)


# ---- Flashing with a command, and TRACE32


def test_flash_with_a_command(files):
    program = "import sys; print(sys.argv[1]); sys.exit(0 if sys.argv[1] == 'good.hex' else 4)"
    files.project_data["commands"] = {"flash": {"run": [sys.executable, "-c", program, "$hex"]}}
    bench = _bench(files, "trace32", {"driver": "simulated-debugger"})
    profile = FlashProfile.model_validate({"route": "command", "command": "flash"})
    assert flash(Context(bench, {"hex": "good.hex"}), profile) == "exit code 0"
    with pytest.raises(BenchError, match="flash ended with 4: bad.hex"):
        flash(Context(bench, {"hex": "bad.hex"}), profile)
    with pytest.raises(NotSetUp, match="the build has no hex"):
        flash(Context(bench, {}), profile)


class T32:
    """Remembers what TRACE32 was told to do"""

    def __init__(self):
        self.done, self.running, self.error = [], False, ""
        self.options, self.printed, self.records, self.size = {}, "", 0, 1000
        self.variable = types.SimpleNamespace(
            read=lambda name: types.SimpleNamespace(value=len(name)),
            write=lambda name, value: self.done.append(f"{name}={value}"),
        )

    def cmd(self, text):
        self.done.append(text)
        if text.startswith("PRinTer.FILE "):
            self.file = text.split('"')[1]
        if text.startswith("WinPrint.") and self.printed:
            with open(self.file, "w", encoding="utf-8") as file:
                file.write(self.printed)

    def cmm(self, text, timeout):
        self.done.append(text)
        if "slow" in text:
            raise TimeoutError

    def go(self):
        self.running = True

    def break_(self):
        self.running = False

    def fnc(self, text):
        found = {
            "STATE.RUN()": self.running,
            "ERROR.OCCURRED()": bool(self.error),
            "SNOOPer.RECORDS()": self.records,
            "SNOOPer.SIZE()": self.size,
            "Var.ADDRESS(Speed)": "D:0x70000100",
            "Var.ADDRESS(Door)": "D:0x70000104",
            "Var.ADDRESS(Door_Bit)": "D:0x70000104",
        }
        return found.get(text, self.error)

    def disconnect(self):
        self.done.append("disconnect")


@pytest.fixture
def t32(files, monkeypatch):
    """TRACE32 and the debugger of a bench that is connected to it"""
    program = T32()
    module = types.ModuleType("lauterbach.trace32.rcl")
    module.connect = lambda **options: program.options.update(options) or program
    module.BaseError = RuntimeError
    for name in ("lauterbach", "lauterbach.trace32"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["lauterbach.trace32"].rcl = module
    monkeypatch.setitem(sys.modules, "lauterbach.trace32.rcl", module)

    def connect(**settings):
        bench = _bench(files, "trace32", {"driver": "trace32"} | settings)
        bench.devices["trace32"].connect()
        return program, bench.devices["trace32"]

    return connect


def test_trace32(t32, tmp_path):
    program, debugger = t32(attach="SYStem.Attach")
    assert (program.options["protocol"], program.options["port"]) == ("TCP", 20000)
    assert debugger.read("Speed") == 5
    debugger.write("Test_Speed", 3)
    debugger.reconnect()
    assert program.running and program.done[-2:] == ["Test_Speed=3", "SYStem.Attach"]
    script = tmp_path / "flash.cmm"
    script.write_text("ENDDO")
    debugger.run_script(script, ["app.hex"], 1)
    assert program.done[-1] == f'"{script}" "app.hex"'
    program.error = "no target power"
    with pytest.raises(BenchError, match="flash.cmm: no target power"):
        debugger.run_script(script, [], 1)
    slow = tmp_path / "slow.cmm"
    slow.write_text("")
    with pytest.raises(BenchError, match="did not end within 1 s"):
        debugger.run_script(slow, [], 1)
    with pytest.raises(BenchError, match="no script"):
        debugger.run_script(tmp_path / "none.cmm", [], 1)
    debugger.close()


def test_trace32_over_udp_and_values_without_a_number(t32):
    program, debugger = t32(protocol="UDP", packlen=1024)
    assert (program.options["protocol"], program.options["packlen"]) == ("UDP", 1024)
    answers = iter([True, "OPEN"])
    program.variable.read = lambda name: types.SimpleNamespace(value=next(answers))
    assert debugger.read("Door_Open") == 1
    with pytest.raises(BenchError, match="Door_State is not a number: 'OPEN'"):
        debugger.read("Door_State")


# The columns that the reference tools of the bench read, with an enumeration and a truth value
RECORDS = """"B::SNOOPer.List Address Data TIme.Back Mark Var"
"record","address","data","ti.back","mark","var"
"-0000000004","D:70000100","0000002A","5.000000","----","Speed","42",
"-0000000003","D:70000104","01","0.000020","----","Door","OPEN","1",
"-0000000002","D:70000100","FFFFFFFE","0.010000","----","Speed","-2",
"-0000000001","D:70000104","10","20.000us","----","Door","TRUE",
"""


def test_trace32_records_variables(t32):
    program, debugger = t32()
    with pytest.raises(BenchError, match="stands still"):
        debugger.start_recording(["Speed"], 0.01)
    program.running = True
    with pytest.raises(SpecError, match="Door_Bit and Door have the same address"):
        debugger.start_recording(["Door", "Door_Bit"], 0.01)
    debugger.start_recording(["Speed", "Door"], 0.01)
    assert "SNOOPer.SELect V.RANGE(Speed) V.RANGE(Door)" in program.done
    assert {"SNOOPer.Rate 10ms", "SNOOPer.SIZE 120000."} <= set(program.done)
    assert program.done[-1] == "SNOOPer.Arm"
    with pytest.raises(SpecError, match="still recording"):
        debugger.start_recording(["Speed"], 0.01)
    program.printed, program.records = RECORDS, 4
    found = debugger.stop_recording()
    assert found["Speed"] == [(0, 42), (pytest.approx(0.01002), -2)]
    assert found["Door"] == [(pytest.approx(0.00002), 1), (pytest.approx(0.01004), 16)]
    assert program.done[-1] == "SNOOPer.RESet" and debugger.stop_recording() == {}


@pytest.mark.parametrize(
    ("printed", "records", "size", "problem"),
    [
        (RECORDS, 0, 1000, "recorded nothing"),
        (RECORDS, 1000, 1000, "longer than 600 s"),
        (RECORDS, 5, 1000, "printed 4 of 5 records"),
        (RECORDS.replace("70000104", "70000999"), 4, 1000, "cannot read this record"),
        (RECORDS.replace('"42",', '"1","2","3",'), 4, 1000, "cannot read this record"),
        ("\n".join(RECORDS.splitlines()[:3]), 1, 1000, "no value of Door"),
        ("", 4, 1000, "It has to run on this PC"),
    ],
)
def test_a_recording_with_a_gap_is_an_error(t32, printed, records, size, problem):
    program, debugger = t32(timeout=0.3)
    program.running = True
    debugger.start_recording(["Speed", "Door"], 0.01)
    program.printed, program.records, program.size = printed, records, size
    with pytest.raises(BenchError, match=problem):
        debugger.stop_recording()
    assert program.done[-1] == "SNOOPer.RESet"


def test_ni_analog_lines_in_the_unit_of_the_signal(ni):
    ni._tasks["CURRENT"].value = 0.35
    assert ni.get("CURRENT") == pytest.approx(2.5) and ni.unit("CURRENT") == "A"
    ni.set("SUPPLY", 12)  # behind an amplifier with the factor 4
    assert ni._tasks["SUPPLY"].value == 3
    with pytest.raises(SpecError, match="between 0 and 20 V"):
        ni.set("SUPPLY", 24)


def test_ni_pwm(ni):
    ni.set_pwm("WHEEL", 250, 30)
    first = ni._tasks["WHEEL"]
    assert first.value == (250, 0.7) and first.started  # active low
    ni.set_pwm("WHEEL", 500, 50)
    assert first.closed and ni._tasks["WHEEL"].value == (500, 0.5)
    ni.safe_state()
    assert "WHEEL" not in ni._tasks
    with pytest.raises(SpecError, match="needs a frequency"):
        ni.set("WHEEL", True)
    with pytest.raises(SpecError, match="is an output"):
        ni.get("WHEEL")

    NiTask.pulses = types.SimpleNamespace(freq=199.5, duty_cycle=0.25)
    assert ni.get_pwm("FAN") == (199.5, 25) and NiTask.last.closed
    assert ni.get("FAN") == 199.5 and ni.unit("FAN") == "Hz"
    NiTask.pulses = RuntimeError("no samples")
    with pytest.raises(BenchError, match="cannot measure FAN"):
        ni.get_pwm("FAN")
    NiTask.pulses.error_code = -200284  # the line stands still, and that is a result
    assert ni.get_pwm("FAN") == (0, 0)


# ---- Measuring devices and loads


class Meter:
    """A meter and a load in one: remembers its commands"""

    def __init__(self):
        self.done, self.errors, self.current = [], [], "2.5E-01"

    def __call__(self, connection):
        for line in connection.rfile:
            command = line.decode().strip()
            self.done.append(command)
            reply = {"*IDN?": "ACME,LOAD 7,1", "MEAS:CURR?": self.current}.get(command)
            if command == "SYST:ERR?":
                reply = self.errors.pop(0) if self.errors else '0,"No error"'
            elif command == "CURR 9":
                self.errors.append('-222,"Data out of range"')
            if reply is not None:
                connection.wfile.write(reply.encode() + b"\n")


@pytest.fixture
def meter(files):
    from ecu_smoke.simulation.world import _Server

    device = Meter()
    server = _Server(device)
    lines = {
        "LAMP_CURRENT": {"read": "MEAS:CURR?", "factor": 10, "unit": "A"},
        "LOAD": {
            "set": "CURR {value}",
            "activate": "INP ON",
            "release": "INP OFF",
            "max": 9,
            "unit": "A",
        },
        "RELAY": {"activate": "ROUT ON", "release": "ROUT OFF"},
    }
    address = f"TCPIP::127.0.0.1::{server.port}::SOCKET"
    settings = {"driver": "scpi-io", "address": address, "identity": "LOAD 7", "lines": lines}
    bench = _bench(files, "meter", settings)
    bench.devices["meter"].connect()
    yield device, bench.devices["meter"]
    bench.devices["meter"].close()
    server.stop()


def test_a_device_whose_commands_are_in_the_bench_file(meter):
    device, lines = meter
    assert lines.identify() == "ACME,LOAD 7,1"
    assert lines.get("LAMP_CURRENT") == 2.5 and lines.unit("LAMP_CURRENT") == "A"
    device.done.clear()
    lines.set("LOAD", 0.00005)
    lines.set("RELAY", True)
    lines.safe_state()
    sent = [x for x in device.done if x != "SYST:ERR?"]
    assert sent == ["CURR 0.00005", "INP ON", "ROUT ON", "INP OFF", "ROUT OFF"]
    with pytest.raises(BenchError, match="out of range"):
        lines.set("LOAD", 9)
    for line, value, reason in [
        ("LOAD", 10, "between 0 and 9 A"),
        ("LAMP_CURRENT", True, "is an input"),
        ("LAMP_CURRENT", 1, "only be switched"),
        ("RELAY", 3, "only be switched"),
    ]:
        with pytest.raises(SpecError, match=reason):
            lines.set(line, value)
    with pytest.raises(SpecError, match="is an output"):
        lines.get("LOAD")
    device.current = "OVLD"
    with pytest.raises(BenchError, match="not a number"):
        lines.get("LAMP_CURRENT")


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ({"unit": "A"}, "needs read, set or activate"),
        ({"set": "CURR {value}", "max": 1}, "needs release"),
        ({"set": "CURR {value}", "release": "INP OFF"}, "and max"),
        ({"set": "CURR 1", "release": "INP OFF", "max": 1}, "needs {value}"),
    ],
)
def test_a_line_that_could_not_be_made_harmless(files, line, reason):
    settings = {"driver": "scpi-io", "address": "x", "identity": "x", "lines": {"A": line}}
    with pytest.raises(SpecError, match=reason):
        _bench(files, "meter", settings)


# ---- Power supplies


class Toellner:
    """Two outputs behind Telnet: asks for the terminal, greets, and splits its answers"""

    def __init__(self):
        self.done, self.channel, self.bits, self.trips = [], 1, 0, False
        self.volts, self.on = {1: 0.0, 2: 0.0}, {1: False, 2: False}
        self.terminal = b""

    def answer(self, text):
        self.done.append(text)
        command, _, value = text.partition(" ")
        if command == "*IDN?":
            return "TOELLNER,TOE8952-20,123,1.0"
        if command == "*ESR?":
            bits, self.bits = self.bits | 0x80, 0  # it was switched on: no error
            return str(bits)
        if command == ":INST:NSEL":
            self.channel = int(value)
        elif command == ":VOLT":
            self.volts[self.channel] = float(value)
        elif command == ":OUTP":
            self.on[self.channel] = value == "ON" and not self.trips
        elif command == ":OUTP:STATE?":
            return str(int(self.on[self.channel]))
        elif command == ":MEAS:VOLT?":
            return str(self.volts[self.channel] if self.on[self.channel] else 0.0)
        elif command not in ("*CLS", "SYST:LANG", ":CURR", ":VOLT:PROT"):
            self.bits |= 0x20
        return None

    def __call__(self, connection):
        out = connection.wfile
        out.write(bytes([255, 253, 24, 255, 251, 1, 255]))  # the last command is cut
        out.write(bytes([253, 3]) + b"Welcome\r\n" + bytes([255, 250, 24, 1, 255, 240]))
        # WILL and the type of the terminal, DONT echo, WONT suppress go-ahead
        self.terminal = connection.rfile.read(3 + 3 + 3 + 15)
        for line in connection.rfile:
            if (reply := self.answer(line.decode().strip())) is not None:
                out.write(b"\r\n" + reply.encode()[:1])
                out.write(reply.encode()[1:] + b"\r\n")


@pytest.fixture
def toellner(files):
    from ecu_smoke.simulation.world import _Server

    device = Toellner()
    server = _Server(device)
    address = f"telnet://127.0.0.1:{server.port}"
    settings = {"driver": "scpi-power", "profile": "toellner-toe8952", "address": address}
    supply = _bench(files, "toe", settings).devices["toe"]
    supply.connect()
    yield device, supply
    supply.close()
    server.stop()


def test_a_supply_behind_telnet(toellner):
    device, supply = toellner
    assert device.done[:4] == ["*IDN?", "*CLS", "*ESR?", "SYST:LANG CIIL"]
    assert sorted(device.terminal.split(b"\xff")) == sorted(
        [b"", b"\xfb\x18", b"\xfe\x01", b"\xfc\x03", b"\xfa\x18\x00DEC-VT100", b"\xf0"]
    )
    supply.set_output(2, 13.5, 3)
    supply.protect(2, 16)
    supply.switch(2, True)
    assert (supply.voltage(2), supply.voltage(1)) == (13.5, 0)
    assert device.on == {1: False, 2: True}
    supply.switch(2, False)
    assert supply.voltage(2) == 0
    with pytest.raises(SpecError, match="at most 20 V"):
        supply.set_output(1, 24, 1)
    with pytest.raises(BenchError, match=":WRONG: 160"):
        supply._do(":WRONG")


def test_an_output_that_its_protection_switches_off_is_a_bench_error(toellner, monkeypatch):
    monkeypatch.setattr("ecu_smoke.drivers.scpi_power.SWITCH_TIME", 0.1)
    device, supply = toellner
    device.trips = True
    with pytest.raises(BenchError, match="channel 1 stays off. Has its protection"):
        supply.switch(1, True)


def test_commands_do_not_wait_for_each_other(toellner, files):
    """Without TCP_NODELAY, each of them takes 40 ms."""
    project, config, _ = files.load()
    with Bench(config, project) as bench:
        start = time.monotonic()
        for _ in range(20):
            bench.devices["dp832"].set_output(1, 5, 1)
        assert time.monotonic() - start < 0.4
    telnet = toellner[1]._visa._socket
    assert telnet.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)


def test_telnet_without_an_answer(files):
    from ecu_smoke.drivers.telnet import Telnet
    from ecu_smoke.simulation.world import _Server

    server = _Server(lambda connection: connection.rfile.readline())  # then it hangs up
    place = Telnet("127.0.0.1", server.port, 0.2)
    with pytest.raises(OSError):
        place.query("*IDN?")
    place.close()
    server.stop()
    settings = {"driver": "scpi-power", "profile": "toellner-toe8952", "address": "telnet://[::"}
    with pytest.raises(BenchError, match="does not answer"):
        _bench(files, "toe", settings).devices["toe"].connect()


def test_scan_gives_the_settings_for_a_bench_file(monkeypatch, capsys):
    import can
    import pyvisa
    from serial.tools import list_ports

    from ecu_smoke.cli import main

    channel = types.SimpleNamespace(name="VN1630A Channel 2")
    found = {"channel": 1, "serial": 585416, "supports_fd": True, "vector_channel_config": channel}
    monkeypatch.setattr(can, "detect_available_configs", lambda interfaces: [found])
    ports = [("COM5", "Relay", "0012"), ("COM1", "Plain", None)]
    named = [
        types.SimpleNamespace(device=d, description=t, serial_number=number)
        for d, t, number in ports
    ]
    monkeypatch.setattr(list_ports, "comports", lambda: named)
    monkeypatch.setattr(pyvisa, "ResourceManager", lambda _: 1 / 0)
    assert main(["scan"]) == 0
    text = capsys.readouterr().out
    assert "VN1630A Channel 2, CAN FD\n" in text
    assert "interface: vector, channel: 1, options: {serial: 585416}" in text
    assert 'usb_serial: "0012"' in text and "port: COM1" in text
    assert "cannot be searched" in text


def test_the_command_line_checks_and_describes(files, capsys):
    from ecu_smoke.cli import main

    files.tests("tests:\n- {id: A-001, title: Waits, steps: [{wait: 1ms}]}")
    files.load()
    place = str(files.folder)
    project = ["-t", f"{place}/suite", "-p", f"{place}/project.yaml"]
    assert main(["validate", *project]) == 0
    assert main(["spec", "-t", f"{place}/suite"]) == 0
    assert "### A-001: Waits" in capsys.readouterr().out
    assert main(["check", "-p", f"{place}/project.yaml", "-b", f"{place}/bench.yaml"]) == 0
    assert "RIGOL" in capsys.readouterr().out
    for kind in ("tests", "steps"):
        assert main(["schema", kind]) == 0
    assert '"uds.read"' in capsys.readouterr().out
    assert subprocess.run([sys.executable, "-m", "ecu_smoke.cli", "--help"]).returncode == 0
