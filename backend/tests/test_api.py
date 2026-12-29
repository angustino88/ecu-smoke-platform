from datetime import UTC, datetime, timedelta

import pytest
from conftest import Person, upload
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import jobs
from app.main import app
from app.models import Bench, Run, Schedule, Snapshot, utcnow
from app.services import builds, runs
from app.services.errors import ServiceError
from app.services.schedules import next_time


def test_nothing_without_sign_in(database):
    http = TestClient(app)
    for path in ("/projects", "/runs", "/benches", "/admin/people", "/builds?project=demo"):
        assert http.get(f"/api/v1{path}").status_code == 401
    assert http.post("/api/v1/agent/lease", json={}).status_code == 401
    assert http.get("/api/v1/auth/config").json()["dev_login"] is True


def test_roles(viewer, tester):
    viewer.get("/projects")
    viewer.call("POST", "/runs", 403, kind="check", bench="sim")
    tester.call("POST", "/admin/assets", 403)
    tester.call("POST", "/benches/sim/token", 403)


def test_other_websites_cannot_change_anything(tester):
    answer = tester.http.post(
        "/api/v1/runs", json={"kind": "check", "bench": "sim"}, headers={"Origin": "http://evil"}
    )
    assert answer.status_code == 403


def test_broken_files_are_reported(viewer):
    answer = viewer.get("/projects")
    assert [p["name"] for p in answer["projects"]] == ["demo"]
    assert "valuess" in answer["problems"][0]
    assert answer["problems"][0].startswith("projects/broken/project.yaml")


def test_tests_of_the_platform_and_own_ones(tester):
    test = {"title": "Lamp", "steps": [{"t32.write": {"variable": "Test_Lamp", "value": 1}}]}
    path = "/projects/demo/tests/BCM-LAMP-001"
    saved = tester.call("PUT", path, content=test)
    assert (saved["version"], saved["results"][0]["status"]) == (1, "ready")
    listed = {t["id"]: t["layer"] for t in tester.get("/projects/demo/tests")}
    assert listed == {"BASE-001": "platform", "BCM-LAMP-001": "web"}

    tester.call("PUT", path, 409, content=test)  # a new one with the same ID
    assert tester.call("PUT", path, content=test | {"title": "New"}, version=1)["version"] == 2
    tester.call("PUT", path, 409, content=test, version=1)  # somebody was faster
    versions = tester.get("/documents/test/demo/BCM-LAMP-001/versions")
    assert [v["content"]["title"] for v in versions] == ["New", "Lamp"]

    found = tester.get(path)
    assert found["specification"][-1]["action"] == "Write Test_Lamp = 1"
    tester.call("DELETE", path, 204)
    assert len(tester.get("/projects/demo/tests")) == 1
    tester.call("DELETE", "/projects/demo/tests/BASE-001", 404)
    assert tester.call("PUT", path, content=test)["version"] == 3  # the old versions stay


@pytest.mark.parametrize(
    ("name", "steps", "status", "reason"),
    [
        ("X-001", [{"t32.write": {"variable": "Speed", "value": 1}}], 422, "not in `writable"),
        ("X-001", [{"wiat": "1s"}], 422, "Did you mean wait?"),
        ("BASE-001", [{"wait": "1s"}], 422, "BASE-001 is already in"),
        ("X-001", [{"remote.run": {"host": "a", "command": "b"}}], 403, "Only administrators"),
        (
            "X-001",
            [{"group": {"title": "t", "steps": [{"remote.run": {"host": "a", "command": "b"}}]}}],
            403,
            "Only administrators",
        ),
        ("X-001", [{"cmd.run": "format"}], 422, "no command format"),
    ],
)
def test_wrong_tests_are_not_saved(tester, name, steps, status, reason):
    path = f"/projects/demo/tests/{name}"
    answer = tester.call("PUT", path, status, content={"title": "t", "steps": steps})
    assert reason in answer["detail"]


def test_project_data(tester):
    data = tester.get("/projects/demo/data")
    assert data["content"]["values"] == {"start": "800ms"}, "only what the project says itself"
    assert [layer["key"] for layer in data["layers"]] == ["platform", "oem-a", "project"]
    start, pause = data["values"]
    assert (start["type"], start["about"], start["max"]) == (
        "time",
        "Longest time from power on",
        5,
    )
    assert (start["value"], start["origin"], start["tests"]) == ("800ms", "project", ["BASE-001"])
    assert [said["from"] for said in start["said"]] == ["oem-a", "project"]
    assert (pause["value"], pause["default"], pause["origin"]) == ("2ms", "1ms", "oem-a")
    assert data["hints"] == []

    saved = tester.call("PUT", "/projects/demo/data", content=data["content"] | {"values": {}})
    assert saved["results"][0]["status"] == "ready", "the value of the customer counts now"
    data = tester.get("/projects/demo/data")
    assert data["values"][0]["origin"] == "oem-a"
    content = data["content"] | {"values": {"start": None}}
    saved = tester.call("PUT", "/projects/demo/data", content=content, version=1)
    assert "start is missing" in saved["results"][0]["reason"]
    for content, text in (
        ({"commands": {}}, "only be changed in the file"),
        ({"values": {"start": 800}}, "values.start: 800 is not a time"),
        ({"values": {"start": "9s"}}, "values.start: 9s is more than 5 s"),
        ({"adjust": {"BASE-009": {"reason": "Not there"}}}, "there is no test BASE-009"),
    ):
        answer = tester.call("PUT", "/projects/demo/data", 422, content=content, version=2)
        assert text in answer["detail"]


def test_a_shared_test_is_adjusted_for_this_project(tester):
    content = tester.get("/projects/demo/data")["content"]
    change = {"reason": "This ECU starts slowly", "level": "full", "values": {"start": "2s"}}
    content["adjust"]["BASE-001"] = change
    tester.call("PUT", "/projects/demo/data", content=content)
    found = tester.get("/projects/demo/tests/BASE-001")
    assert (found["layer"], found["team"]) == ("platform", "Base team")
    assert found["own"] == {"adjust": change, "skip": None, "references": None}
    assert found["adjusted"] == ["web: This ECU starts slowly"]
    assert (found["values"][0]["value"], found["values"][0]["origin"]) == ("2s", "web")
    assert found["links"] == {"CB-1": "https://alm.example.com/1"}
    start = tester.get("/projects/demo/data")["values"][0]
    assert start["value"] == "800ms", "all other tests keep the value of the project"
    assert start["only"] == [{"test": "BASE-001", "value": "2s", "from": "web"}]
    [listed] = tester.get("/projects/demo/tests")
    assert (listed["level"], listed["owner"]) == ("full", "Base team")
    page = tester.http.get("/api/v1/projects/demo/specification")
    assert "This ECU starts slowly" in page.text
    assert "sandbox" in page.headers["content-security-policy"]


def test_the_layers_of_a_project_are_listed(viewer):
    [project] = viewer.get("/projects")["projects"]
    assert [(x["name"], x["version"], x["team"]) for x in project["layers"]] == [
        ("P", "1.0.0", "Base team"),
        ("OEM A", "2.0.0", "Team OEM A"),
    ]
    assert project["components"] == {"BASE": "Base", "OEMA": "Requirements of OEM A"}


def test_a_commit_that_an_older_server_has_loaded(viewer, database):
    with database() as s:
        snapshot = s.scalar(select(Snapshot))
        content = snapshot.content["projects"]["demo"]
        old = {k: v for k, v in content.items() if k not in ("layers", "components")}
        snapshot.content = snapshot.content | {"projects": {"demo": old}}
        s.commit()
    [project] = viewer.get("/projects")["projects"]
    assert (project["layers"], project["components"]) == ([], {})


def test_builds(tester, viewer):
    build = upload(tester)
    assert (build["version"], build["files"][0]["kind"], build["complete"]) == (
        "1.4.2",
        "hex",
        True,
    )
    path = f"/api/v1/builds/{build['id']}/files"
    assert tester.http.put(f"{path}/b.hex?kind=hex", content=b"x").status_code == 409
    assert viewer.http.get(f"{path}/app.hex").content == b":00000001FF\n"
    assert tester.http.get(f"{path}/..%2F..%2Fx").status_code == 404
    tester.call("DELETE", f"/builds/{build['id']}", 204)
    assert not builds.folder(build["id"]).exists()


def test_no_way_out_of_the_folder(tester):
    build = tester.call("POST", "/builds", project="demo", version="1")
    for name in ("..", ".hidden", "a%5Cb", "a%00b"):
        answer = tester.http.put(f"/api/v1/builds/{build['id']}/files/{name}?kind=x", content=b"x")
        assert answer.status_code in (404, 405, 422), name


def test_a_run_needs_a_bench_that_fits(tester, pipeline):
    answer = tester.call(
        "POST",
        "/runs",
        422,
        kind="try",
        project="demo",
        bench="small",
        steps=[{"power.off": {"rails": ["KL30"]}}],
    )
    assert answer["detail"] == "Bench small has no rail:KL30."
    answer = tester.call("POST", "/runs", 422, pipeline_id=pipeline, variables={"x": 1})
    assert "no variable x" in answer["detail"]


INFO = {"agent": "1", "framework": "1", "system": "test"}


def _lease(database, bench="sim"):
    with database() as s:
        found = runs.lease(s, bench, INFO)
        return found and (found[0].id, found[1])


def test_queue(tester, pipeline, database):
    first = tester.call("POST", "/runs", pipeline_id=pipeline)["id"]
    second = tester.call("POST", "/runs", pipeline_id=pipeline, bench="small")["id"]
    third = tester.call("POST", "/runs", kind="check", bench="sim")["id"]
    assert _lease(database, "small")[0] == first  # any bench that fits
    with database() as s:
        s.get(Bench, "sim").blocked = "Relay broken"
    assert _lease(database)[0] == third  # only checks run on a blocked bench
    tester.call("POST", f"/runs/{second}/cancel")
    assert tester.get(f"/runs/{second}")["verdict"] == "canceled"
    tester.call("POST", f"/runs/{second}/cancel", 409)


def test_booking(admin, tester, pipeline, database):
    tester.call("POST", "/benches/sim/booking", 204, hours=1)
    admin.call("POST", "/benches/sim/booking", 409, hours=1)
    other = admin.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    own = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    assert _lease(database)[0] == own
    with database() as s:
        runs.finish(s, s.get(Run, own), {"verdict": "passed"})
    assert _lease(database) is None
    tester.call("DELETE", "/benches/sim/booking", 204)
    assert _lease(database)[0] == other


def test_lost_contact(tester, pipeline, database):
    run_id = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    _, token = _lease(database)
    old = utcnow() - timedelta(minutes=11)
    with database() as s:
        run = s.get(Run, run_id)
        run.started_at = run.last_contact = old
    with database() as s:
        runs.give_up_lost(s)
    assert tester.get(f"/runs/{run_id}")["state"] == "queued"  # the agent never knew about it

    _, token = _lease(database)
    with database() as s:
        s.get(Run, run_id).last_contact = old
    with database() as s:
        assert runs.give_up_lost(s) == 1
    assert tester.get(f"/runs/{run_id}")["verdict"] == "error"
    bench = next(b for b in tester.get("/benches") if b["name"] == "sim")
    assert "Contact lost during run" in bench["blocked"]

    # The network is back, and the result still counts. The bench stays blocked until a look at it.
    headers = {"Authorization": f"Bearer {token}"}
    http = TestClient(app, headers=headers)
    path = f"/api/v1/agent/runs/{run_id}"
    assert http.post(f"{path}/events", json={"events": []}).json()["cancel"] is True
    assert http.post(f"{path}/finish", json={"verdict": "passed"}).status_code == 204
    assert tester.get(f"/runs/{run_id}")["verdict"] == "passed"
    assert http.post(f"{path}/finish", json={"verdict": "failed"}).status_code == 404


def test_an_agent_that_lost_its_run(tester, pipeline, database):
    run_id = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    _lease(database)
    again = _lease(database)  # the first answer got lost on its way: nothing has started
    assert again[0] == run_id
    http = TestClient(app, headers={"Authorization": f"Bearer {again[1]}"})
    http.post(f"/api/v1/agent/runs/{run_id}/events", json={"events": []})
    assert _lease(database) is None  # now it had started
    run = tester.get(f"/runs/{run_id}")
    assert (run["verdict"], "without the result" in run["reason"]) == ("error", True)
    assert next(b for b in tester.get("/benches") if b["name"] == "sim")["blocked"]


def test_events_that_come_twice_or_too_early(tester, pipeline, database):
    run_id = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    _, token = _lease(database)
    http = TestClient(app, headers={"Authorization": f"Bearer {token}"})

    def send(*numbers):
        at = datetime.now(UTC).isoformat()
        events = [{"number": n, "kind": "x", "at": at, "data": {"n": n}} for n in numbers]
        path = f"/api/v1/agent/runs/{run_id}/events"
        return http.post(path, json={"events": events}).json()["last"]

    assert [send(1, 2), send(2, 3), send(5), send(4, 5)] == [2, 3, 3, 5]
    answer = tester.get(f"/runs/{run_id}/events?after=3")
    assert [e["number"] for e in answer["events"]] == [4, 5]


def test_the_token_of_a_run_is_only_good_for_this_run(tester, pipeline, database):
    first = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]
    second = tester.call("POST", "/runs", pipeline_id=pipeline, bench="small")["id"]
    _, token = _lease(database)
    _lease(database, "small")
    http = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert http.get(f"/api/v1/agent/runs/{first}/assets").status_code == 200
    assert http.get(f"/api/v1/agent/runs/{second}/assets").status_code == 404
    assert http.post("/api/v1/agent/lease", json=INFO).status_code == 401


def test_register_token_works_once(admin):
    token = admin.call("POST", "/benches/sim/token")["token"]
    http = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert http.post("/api/v1/agent/register", json={}).json()["bench"] == "sim"
    assert http.post("/api/v1/agent/register", json={}).status_code == 401


# ---- Schedules


def test_next_time():
    winter = datetime(2026, 1, 9, 22, 0, tzinfo=UTC)  # a Friday
    assert next_time("0 22 * * 1-5", "Europe/Berlin", winter) == datetime(
        2026, 1, 12, 21, 0, tzinfo=UTC
    )
    for cron, zone in (("bad", "UTC"), ("0 0 * * *", "Mars/One")):
        with pytest.raises(ServiceError):
            next_time(cron, zone, winter)


def test_a_missed_schedule_starts_once(tester, pipeline, database):
    path = f"/pipelines/{pipeline}/schedules"
    schedule = tester.call("POST", path, kind="time", cron="0 * * * *", timezone="Asia/Ho_Chi_Minh")
    with database() as s:
        s.get(Schedule, schedule["id"]).next_at = utcnow() - timedelta(days=2)
    jobs.tick()
    jobs.tick()
    found = tester.get("/runs")["items"]
    assert [(r["trigger"], r["created_by"]) for r in found] == [("time", "Schedule")]
    tester.call("POST", path, 422, kind="time", cron="every day")


def test_a_new_build_starts_its_pipelines_and_replaces_the_waiting_run(tester, pipeline):
    tester.call("POST", f"/pipelines/{pipeline}/schedules", kind="build")
    upload(tester, "1")
    upload(tester, "2")
    new, old = tester.get("/runs")["items"]
    assert (new["build_version"], new["state"]) == ("2", "queued")
    assert (old["build_version"], old["verdict"]) == ("1", "canceled")


def test_a_schedule_that_cannot_start_says_why(tester, pipeline, database):
    path = f"/pipelines/{pipeline}/schedules"
    schedule = tester.call("POST", path, kind="time", cron="0 * * * *")
    with database() as s:
        found = s.get(Schedule, schedule["id"])
        found.next_at, found.bench = utcnow(), "gone"
    jobs.tick()
    assert tester.get("/pipelines")[0]["schedules"][0]["problem"] == "There is no bench gone."
    assert tester.get("/runs")["total"] == 0


# ---- People


def test_people(admin):
    other = Person("Tom", "tester")
    tom = next(p for p in admin.get("/admin/people") if p["name"] == "Tom")
    ada = next(p for p in admin.get("/admin/people") if p["name"] == "Ada")
    admin.call("PUT", f"/admin/people/{ada['id']}", 409, role="viewer")
    admin.call("PUT", f"/admin/people/{tom['id']}", 204, role="viewer", active=False)
    other.get("/projects", 401)
    assert "made inactive viewer" in [a["action"] for a in admin.get("/admin/audit")]


def test_variables_of_an_elf_file(tmp_path):
    import subprocess

    source = tmp_path / "a.c"
    source.write_text("int DoorCtrl_State; static short Motor_Current = 3; void f(void) {}")
    if subprocess.run(["sh", "-c", "command -v cc"], capture_output=True).returncode:
        pytest.skip("needs a C compiler")
    subprocess.run(["cc", "-c", source, "-o", tmp_path / "a.elf"], check=True)
    assert builds.variables(tmp_path / "a.elf") == {"DoorCtrl_State", "Motor_Current"}
    (tmp_path / "b.elf").write_bytes(b"not an ELF file")
    assert builds.variables(tmp_path / "b.elf") == set()


def test_no_run_starts_twice(tester, database):
    from concurrent.futures import ThreadPoolExecutor

    steps = [{"wait": "1ms"}]
    wanted = {
        tester.call("POST", "/runs", kind="try", project="demo", steps=steps)["id"]
        for _ in range(12)
    }

    def work(bench: str) -> list[int]:
        done = []
        while found := _lease(database, bench):
            done.append(found[0])
            with database() as s:
                runs.finish(s, s.get(Run, found[0]), {"verdict": "passed"})
        return done

    with ThreadPoolExecutor() as pool:
        first, second = pool.map(work, ["sim", "small"])
    assert first and second
    assert sorted(first + second) == sorted(wanted)


def test_scripts_only_come_from_the_project(tester):
    for script in ("/etc/passwd", "../../platform/set.yaml"):
        steps = [{"t32.script": {"script": script}}]
        body = {"content": {"title": "t", "steps": steps}}
        answer = tester.call("PUT", "/projects/demo/tests/X-001", 422, **body)
        assert "in the folder of the project" in answer["detail"]
