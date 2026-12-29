"""Drivers of real devices with a stand-in for the library of the manufacturer, and flashing"""

import subprocess
import sys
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

    def _add(self, channel, **_):
        self.kind = channel

    def write(self, value, auto_start):
        self.value = value

    def read(self):
        return self.value

    def close(self):
        self.closed = True


@pytest.fixture
def ni(files, monkeypatch):
    usb = types.SimpleNamespace(product_type="USB-6001", serial_num=0x1D2F)
    system = types.SimpleNamespace(local=lambda: types.SimpleNamespace(devices=[usb]))
    library = types.ModuleType("nidaqmx")
    library.Task = NiTask
    library.errors = types.SimpleNamespace(Error=RuntimeError)
    library.system = types.SimpleNamespace(System=system)
    monkeypatch.setitem(sys.modules, "nidaqmx", library)
    lines = {
        "KL15": {"channel": "Dev1/port0/line0", "type": "digital-output", "active_low": True},
        "LAMP": {"channel": "Dev1/port0/line1", "type": "digital-input"},
        "SENSOR": {"channel": "Dev1/ao0", "type": "analog-output", "safe": 0.5},
        "MEASURE": {"channel": "Dev1/ai0", "type": "analog-input"},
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
        self.variable = types.SimpleNamespace(
            read=lambda name: types.SimpleNamespace(value=len(name)),
            write=lambda name, value: self.done.append(f"{name}={value}"),
        )

    def cmd(self, text):
        self.done.append(text)

    def cmm(self, text, timeout):
        self.done.append(text)
        if "slow" in text:
            raise TimeoutError

    def go(self):
        self.running = True

    def break_(self):
        self.running = False

    def fnc(self, text):
        found = {"STATE.RUN()": self.running, "ERROR.OCCURRED()": bool(self.error)}
        return found.get(text, self.error)

    def disconnect(self):
        self.done.append("disconnect")


def test_trace32(files, monkeypatch, tmp_path):
    program = T32()
    module = types.ModuleType("lauterbach.trace32.rcl")
    module.connect = lambda **_: program
    module.BaseError = RuntimeError
    for name in ("lauterbach", "lauterbach.trace32"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["lauterbach.trace32"].rcl = module
    monkeypatch.setitem(sys.modules, "lauterbach.trace32.rcl", module)
    bench = _bench(files, "trace32", {"driver": "trace32", "attach": "SYStem.Attach"})
    debugger = bench.devices["trace32"]
    debugger.connect()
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
