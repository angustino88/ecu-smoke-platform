"""A real server, a real agent and the simulated bench"""

import socket
import threading
import time

import pytest
import uvicorn
from conftest import upload
from ecu_smoke_agent.client import Client, Offline
from ecu_smoke_agent.service import Agent

from app.api import agent as agent_api
from app.main import app


@pytest.fixture
def server(admin):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


class Cable(Client):
    """A network that can be unplugged"""

    unplugged = False

    def _call(self, *arguments, **options):
        if self.unplugged:
            raise Offline("cable")
        return super()._call(*arguments, **options)


@pytest.fixture
def agent(admin, server, tmp_path, monkeypatch):
    monkeypatch.setattr(agent_api, "WAIT", 1.0)
    token = admin.call("POST", "/benches/sim/token")["token"]
    client = Cable(server, Client(server).register(token, "test")["token"])
    agent = Agent(client, tmp_path)
    thread = threading.Thread(target=agent.loop, daemon=True)
    thread.start()
    yield agent
    agent.stop.set()
    thread.join(30)


def _wait(person, run_id, condition, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        answer = person.get(f"/runs/{run_id}/events")
        if condition(answer):
            return answer
        time.sleep(0.1)
    raise AssertionError(answer)


def _finished(answer):
    return answer["run"]["state"] == "finished"


def test_build_to_report(tester, pipeline, agent):
    build = upload(tester)
    run_id = tester.call("POST", "/runs", pipeline_id=pipeline, build_id=build["id"])["id"]
    answer = _wait(tester, run_id, _finished)
    run = answer["run"]
    assert (run["verdict"], run["counts"], run["bench"]) == ("passed", {"passed": 1}, "sim"), run
    kinds = [e["kind"] for e in answer["events"]]
    assert kinds[0] == "stage_started" and kinds[-1] == "stage_finished"
    assert {"test_started", "step", "test_finished"} <= set(kinds)
    assert {"report.html", "body.blf"} <= set(run["files"])
    report = tester.http.get(f"/api/v1/runs/{run_id}/files/report.html")
    assert "BASE-001" in report.text
    assert "sandbox" in report.headers["content-security-policy"]
    bench = next(b for b in tester.get("/benches") if b["name"] == "sim")
    assert bench["online"] and "DP832" in bench["devices"]["dp832"]

    # Another version than the one in the ECU has to fail.
    wrong = upload(tester, "9.9.9")
    run_id = tester.call("POST", "/runs", pipeline_id=pipeline, build_id=wrong["id"])["id"]
    run = _wait(tester, run_id, _finished)["run"]
    assert run["verdict"] == "failed" and "tests: 1 failed" in run["reason"]
    history = tester.get("/projects/demo/history")
    assert list(history["tests"][0]["verdicts"].values()) == ["passed", "failed"]


def test_a_person_answers_and_cancels(tester, agent):
    steps = [{"user.confirm": "Is the lamp on?"}, {"wait": "1min"}]
    run = tester.call("POST", "/runs", kind="try", project="demo", bench="sim", steps=steps)
    answer = _wait(tester, run["id"], lambda a: a["questions"])
    assert answer["questions"][0]["message"] == "Is the lamp on?"
    assert len(tester.get("/runs/questions")) == 1
    tester.call("POST", f"/runs/{run['id']}/questions/1", 204, yes=True)
    tester.call("POST", f"/runs/{run['id']}/questions/1", 409, yes=False)

    def answered(answer):
        return any(e["data"].get("detail") == "Tim answered Yes" for e in answer["events"])

    _wait(tester, run["id"], answered)
    tester.call("POST", f"/runs/{run['id']}/cancel")
    end = _wait(tester, run["id"], _finished)["run"]
    assert (end["verdict"], end["reason"]) == ("canceled", "Tim has canceled the run.")


def test_the_run_goes_on_without_network(tester, agent):
    steps = [{"wait": "1s"}, {"wait": "2s"}, {"wait": "1ms"}]
    run = tester.call("POST", "/runs", kind="try", project="demo", bench="sim", steps=steps)
    _wait(tester, run["id"], lambda a: len(a["events"]) >= 2)
    agent.client.unplugged = True
    time.sleep(4)
    assert tester.get(f"/runs/{run['id']}")["state"] == "running"
    agent.client.unplugged = False
    answer = _wait(tester, run["id"], _finished)
    assert answer["run"]["verdict"] == "passed"
    assert [e["number"] for e in answer["events"]] == list(range(1, len(answer["events"]) + 1))


def test_check_of_the_devices(tester, agent):
    run = tester.call("POST", "/runs", kind="check", bench="sim")
    answer = _wait(tester, run["id"], _finished)
    assert answer["run"]["verdict"] == "passed"
    assert {e["data"]["device"] for e in answer["events"]} == {"trace32", "dp832", "body"}


def test_a_crash_of_the_worker_blocks_the_bench(tester, agent, monkeypatch):
    from ecu_smoke_agent import service

    steps = [{"wait": "30s"}]
    run = tester.call("POST", "/runs", kind="try", project="demo", bench="sim", steps=steps)
    real, workers = service.subprocess.Popen, []

    def popen(*arguments, **options):
        workers.append(real(*arguments, **options))
        return workers[-1]

    monkeypatch.setattr(service.subprocess, "Popen", popen)
    _wait(tester, run["id"], lambda a: a["run"]["state"] == "running" and workers)
    workers[0].kill()
    end = _wait(tester, run["id"], _finished)["run"]
    assert end["verdict"] == "error" and "The test program has ended with" in end["reason"]
    assert len(workers) == 2  # the second one has switched the bench off
    bench = next(b for b in tester.get("/benches") if b["name"] == "sim")
    assert "did not end normally" in bench["blocked"]
