"""The agent with a server that only exists in the test. backend/tests has the two real ones."""

import hashlib
import io
import json
import socket
import subprocess
import sys
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest
import yaml

from ecu_smoke_agent import service
from ecu_smoke_agent.client import Client, Offline, Refused, proxy_for
from ecu_smoke_agent.service import Agent

BENCH = {
    "bench": "sim",
    "simulation": "demo",
    "buses": {"body": {"interface": "virtual", "channel": "agent-tests"}},
}
HEX = b":00000001FF\n"


class Server:
    def __init__(self) -> None:
        self.runs: list[dict] = []
        self.received: list[dict] = []
        self.files: dict[str, bytes] = {}
        self.outcomes: list[dict] = []
        self.offline = 0  # so many requests find no server
        self.gone = False
        self.cancel = False
        self.build = HEX
        self.too_large = False

    def _reach(self) -> None:
        if self.offline > 0:
            self.offline -= 1
            raise Offline("no cable")
        if self.gone:
            raise Refused(404, "gone")

    def lease(self, info):
        return self.runs.pop(0) if self.runs else None

    def events(self, run, events):
        self._reach()
        self.received += events
        last = max((e["number"] for e in self.received), default=0)
        return {"last": last, "cancel": self.cancel, "answers": {}}

    def download(self, run, what, target: Path):
        self._reach()
        if what != "assets":
            target.write_bytes(self.build)
            return
        with tarfile.open(target, "w:gz") as tar:
            for name, content in {
                "benches/sim.yaml": BENCH,
                "projects/demo/project.yaml": {"project": "demo"},
                "platform/set.yaml": {"name": "P", "version": "1.0.0"},
            }.items():
                data = yaml.safe_dump(content).encode()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))

    def upload(self, run, file: Path):
        self._reach()
        if self.too_large:
            raise Refused(413, "too large")
        self.files[file.name] = file.read_bytes()

    def finish(self, run, outcome):
        self._reach()
        self.outcomes.append(outcome)


def lease(steps: list, number: int = 1, build: dict | None = None) -> dict:
    return {
        "run": number,
        "token": "t",
        "kind": "pipeline",
        "project": "demo",
        "snapshot": "abc",
        "bench": "sim",
        "data": None,
        "tests": None,
        "pipeline": {"stages": [{"name": "Try", "steps": steps}]},
        "variables": {},
        "build": build,
    }


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def agent(server, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "ALIVE", 0.2)
    return Agent(server, tmp_path)


def test_a_run(server, agent):
    sha = hashlib.sha256(HEX).hexdigest()
    file = {"id": 1, "name": "app.hex", "kind": "hex", "sha256": sha}
    build = {"id": 7, "values": {"sw_version": "1"}, "files": [file]}
    agent.execute(lease([{"wait": "10ms"}], build=build))
    assert server.outcomes[0]["verdict"] == "passed", server.outcomes
    assert [e["number"] for e in server.received] == list(range(1, len(server.received) + 1))
    assert "report.html" in server.files
    assert (agent.home / "builds/7/app.hex").read_bytes() == HEX
    assert not list((agent.home / "runs").iterdir())


def test_too_much_current_blocks_the_bench(server, agent, monkeypatch):
    supply = {"driver": "scpi-power", "profile": "rigol-dp832", "address": "simulated"}
    rail = {"device": "supply", "channel": 1, "voltage": 13.5, "current": 3, "max_voltage": 16}
    monkeypatch.setitem(BENCH, "devices", {"supply": supply})
    monkeypatch.setitem(BENCH, "rails", {"KL30": rail | {"trip_current": 0.1, "trip_time": "0ms"}})
    agent.execute(lease(["power.on", {"wait": "5s"}]))
    (outcome,) = server.outcomes
    assert (outcome["verdict"], outcome["unsafe"]) == ("failed", True)
    assert "KL30 took 0.21 A" in outcome["reason"]
    assert b"KL30,13.5,0.21" in server.files["supply.csv"]


def test_a_changed_build_is_not_flashed(server, agent):
    file = {"id": 1, "name": "app.hex", "kind": "hex", "sha256": "0" * 64}
    agent.execute(lease([{"wait": "1ms"}], build={"id": 7, "values": {}, "files": [file]}))
    outcome = server.outcomes[0]
    assert (outcome["verdict"], outcome["unsafe"]) == ("error", False)
    assert "has changed on its way" in outcome["reason"]


def test_nothing_is_lost_without_the_server(server, agent, monkeypatch):
    prepare = agent._prepare

    def then_unplug(run):
        prepare(run)
        server.offline = 3

    monkeypatch.setattr(agent, "_prepare", then_unplug)
    agent.execute(lease([{"wait": "10ms"}] * 5))
    assert server.outcomes[0]["verdict"] == "passed"
    assert sum(e["kind"] == "step" for e in server.received) == 5


def test_cancel(server, agent):
    server.cancel = True
    agent.execute(lease([{"wait": "1min"}]))
    assert server.outcomes[0]["verdict"] == "canceled"


def test_a_run_that_the_server_no_longer_knows_stops(server, agent):
    prepare = agent._prepare

    def then_forget(run):
        prepare(run)
        server.gone = True

    agent._prepare = then_forget
    agent.execute(lease([{"wait": "1min"}]))
    assert server.outcomes == []


@pytest.mark.parametrize("finished", [True, False])
def test_after_a_restart_of_the_pc(server, agent, finished):
    folder = agent.home / "runs" / "5"
    folder.mkdir()
    payload = lease([], 5)
    agent._prepare(payload)
    (folder / "payload.json").write_text(json.dumps(payload))
    event = {"number": 1, "kind": "x", "at": "", "data": {}}
    (folder / "events.jsonl").write_text(json.dumps(event) + '\n{"number": 2, "ki')
    if finished:
        (folder / "outcome.json").write_text(json.dumps({"verdict": "passed"}))
    agent.stop = threading.Event()
    agent.stop.set()  # only what was left, no new run
    agent.loop()
    assert [e["number"] for e in server.received] == [1]
    outcome = server.outcomes[0]
    assert outcome["verdict"] == ("passed" if finished else "error")
    assert outcome.get("unsafe", False) is not finished


def test_a_file_that_is_too_large_does_not_lose_the_result(server, agent):
    server.too_large = True
    agent.execute(lease([{"wait": "1ms"}]))
    assert server.outcomes[0]["verdict"] == "passed"


@pytest.mark.parametrize(
    ("status", "kind"),
    [(500, Offline), (503, Offline), (429, Offline), (401, Refused), (301, Refused)],
)
def test_answers_of_the_server(status, kind, tmp_path):
    client = Client("http://server")
    answer = httpx.Response(status, headers={"location": "https://server/"})
    client._http = httpx.Client(
        base_url="http://server", transport=httpx.MockTransport(lambda _: answer)
    )
    with pytest.raises(kind):
        client.lease({})
    with pytest.raises(kind):
        client.download({"run": 1, "token": "t"}, "assets", tmp_path / "file")


@pytest.mark.parametrize("error", [Offline("no cable"), Refused(401, "not registered")])
def test_the_agent_waits_when_it_gets_no_work(agent, monkeypatch, error):
    asked, waited = [], []

    def lease(info):
        asked.append(info)
        raise error

    def wait(seconds):
        waited.append(seconds)
        if len(waited) == 3:
            agent.stop.set()

    monkeypatch.setattr(agent.client, "lease", lease, raising=False)
    monkeypatch.setattr(agent.stop, "wait", wait)
    agent.loop()
    assert len(asked) == 3 and min(waited) >= 1


def test_a_run_that_comes_while_the_agent_stops_is_left(server, agent, monkeypatch):
    def lease_then_stop(info):
        agent.stop.set()
        return lease([{"wait": "1ms"}])

    monkeypatch.setattr(server, "lease", lease_then_stop)
    agent.loop()
    assert server.received == server.outcomes == []


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
def test_stop_at_once_and_only_one_agent(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as silent:  # answers nothing, like a long wait
        port = silent.getsockname()[1]
        text = json.dumps({"server": f"http://127.0.0.1:{port}", "token": "t"})
        (tmp_path / "agent.json").write_text(text)
        command = [sys.executable, "-m", "ecu_smoke_agent.cli", "--home", str(tmp_path), "run"]
        first = subprocess.Popen(command)
        silent.settimeout(20)
        connection, _ = silent.accept()
        second = subprocess.run(command, capture_output=True, text=True, timeout=30)
        assert (second.returncode, "Another agent" in second.stderr) == (1, True)
        first.terminate()
        assert first.wait(5) == 0
        connection.close()


@pytest.mark.parametrize(
    "server, proxy",
    [
        ("http://localhost:8080", None),  # also without NO_PROXY
        ("http://127.0.0.1:8080", None),
        ("https://smoke.example", "http://proxy.example:8080"),
        ("http://smoke.example", "http://other.example:8080"),
        ("https://bench.lab.example", None),
    ],
)
def test_proxy_of_the_company(monkeypatch, server, proxy):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("HTTP_PROXY", "other.example:8080")
    monkeypatch.setenv("NO_PROXY", ".lab.example")
    assert proxy_for(server) == proxy
    Client(server).close()


def test_a_local_server_does_not_need_the_proxy(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # nobody is there
    monkeypatch.setenv("NO_PROXY", "")

    class Local(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"bench": "ok"}')

    with HTTPServer(("127.0.0.1", 0), Local) as server:
        threading.Thread(target=server.handle_request, daemon=True).start()
        client = Client(f"http://localhost:{server.server_port}")
        assert client.register("token", "Windows") == {"bench": "ok"}
        client.close()
