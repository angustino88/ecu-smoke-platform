"""Statistics, reviews and comparison of runs"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Run
from app.services import results, runs
from app.services.errors import ServiceError

INFO = {"agent": "1", "framework": "1", "system": "test"}


def _test(name, verdict="passed", reason="", row="", value=100.0):
    good = verdict == "passed"
    measured = {"name": "start time", "unit": "ms", "value": value, "low": None, "high": 800.0}
    step = {"measurements": [measured | {"verdict": "passed" if good else "failed"}]}
    return {
        "id": name,
        "row": row,
        "component": name.split("-")[0],
        "title": f"Title of {name}",
        "verdict": verdict,
        "reason": reason,
        "duration": 2.0,
        "steps": [step],
    }


@pytest.fixture
def do_run(tester, pipeline, database):
    """Starts the pipeline and ends it with these tests, as an agent does it"""

    def work(*tests, build=None, release=None, **options):
        body = {"pipeline_id": pipeline, "build_id": build} | options
        run_id = tester.call("POST", "/runs", **body)["id"]
        with database() as s:
            found, _ = runs.lease(s, "sim", INFO)
            assert found.id == run_id
            verdicts = [t["verdict"] for t in tests]
            wrong = any(v != "passed" for v in verdicts)
            counts = {v: verdicts.count(v) for v in set(verdicts)}
            outcome = {"verdict": "failed" if wrong else "passed", "counts": counts}
            runs.finish(s, found, outcome | {"tests": list(tests), "release": release})
        return run_id

    return work


def test_the_same_problem_with_other_numbers_has_the_same_signature():
    one = results.signature("BodyStatus: mean 32.1 ms, answer 7F 22 31, DTC 0x9A0113")
    assert one == results.signature("BodyStatus: mean 8 ms, answer 7F 10 12, DTC 0xC10000")
    assert one == "BodyStatus: mean # ms, answer #, DTC #"


def test_what_has_changed_since_the_run_before(tester, do_run):
    first = do_run(_test("A-1"), _test("A-2", "failed", "x"), _test("A-3", "failed", "x"))
    second = do_run(
        _test("A-1", "failed", "is 900 ms", value=900),
        _test("A-2"),
        _test("A-3", "error", "y"),
        _test("A-4"),
    )
    answer = tester.get(f"/runs/{second}/tests")
    assert answer["against"]["id"] == first
    found = {t["key"]: t["change"] for t in answer["tests"]}
    assert found == {"A-1": "new failure", "A-2": "fixed", "A-3": "still failing", "A-4": ""}
    assert tester.get(f"/runs/{first}/tests")["against"] is None
    assert tester.get(f"/runs/{first}/tests?against={second}")["missing"] == ["A-4"]

    values = {m["test"]: m for m in tester.get(f"/runs/{second}/measurements")}
    assert (values["A-1"]["value"], values["A-1"]["before"], values["A-1"]["high"]) == (
        900,
        100,
        800,
    )
    assert values["A-4"]["before"] is None


def test_review(tester, viewer, do_run):
    first = do_run(_test("A-1", "failed", "is 900 ms"), _test("A-2"))
    failed, passed = tester.get(f"/runs/{first}/tests")["tests"]
    assert tester.get("/runs")["items"][0]["unreviewed"] == 1
    path = f"/runs/{first}/reviews"
    review = {"tests": [failed["id"]], "cause": "software", "ticket": "BCM-12"}
    viewer.call("POST", path, 403, **review)
    tester.call("POST", path, 422, **(review | {"tests": [passed["id"]]}))
    tester.call("POST", path, 404, **(review | {"tests": [999]}))
    tester.call("POST", path, 204, **review)
    tester.call("POST", path, 204, **(review | {"cause": "bench", "comment": "Loose cable"}))
    found = tester.get(f"/runs/{first}/tests")["tests"][0]
    assert (found["verdict"], found["cause"]) == ("failed", "bench")  # the result stays
    assert [(r["cause"], r["who"]) for r in found["reviews"]] == [
        ("software", "Tim"),
        ("bench", "Tim"),
    ]
    assert tester.get("/runs")["items"][0]["unreviewed"] == 0

    # The next run knows it, although the number is another one. Another reason is something new.
    second = do_run(_test("A-1", "failed", "is 950 ms"), _test("A-2", "failed", "is 950 ms"))
    one, two = tester.get(f"/runs/{second}/tests")["tests"]
    assert (one["known"]["cause"], one["known"]["run"]) == ("bench", first)
    assert one["cause"] is None and two["known"] is None


def test_overview_finds_unstable_and_failing_tests(tester, do_run):
    do_run(_test("A-1"), _test("A-2", "failed", "x"), _test("A-3"))
    do_run(_test("A-1", "failed", "y"), _test("A-2", "failed", "x"), _test("A-3"))
    do_run(_test("A-1"), _test("A-2", "not set up", "z"), _test("A-3"))
    found = tester.get("/projects/demo/overview")
    assert [r["counts"]["passed"] for r in found["runs"]] == [2, 1, 2]
    assert found["pass_rate"] == pytest.approx(5 / 8)
    assert found["pass_rate_before"] is None and found["open"] == 3
    assert [(t["key"], t["failures"], t["runs"]) for t in found["failing"]] == [
        ("A-2", 2, 2),
        ("A-1", 1, 3),
    ]
    assert [(t["key"], t["changes"]) for t in found["unstable"]] == [("A-1", 2)]
    assert found["benches"][0]["name"] == "sim"
    tester.get("/projects/nothing/overview", 404)


def test_who_has_to_look(tester, do_run):
    run_id = do_run(
        _test("A-1", "failed", "x") | {"layer": "platform", "owner": "Base team"},
        _test("A-2", "failed", "x") | {"layer": "oem-a", "owner": "Team OEM A"},
        _test("A-3", "error", "x") | {"layer": "oem-a", "owner": "Team OEM A"},
        _test("A-4"),  # of a bench PC with an older version
    )
    listed = tester.get(f"/runs/{run_id}/tests")["tests"]
    assert (listed[1]["layer"], listed[1]["owner"], listed[3]["owner"]) == (
        "oem-a",
        "Team OEM A",
        "",
    )
    review = {"tests": [listed[1]["id"]], "cause": "bench"}
    tester.call("POST", f"/runs/{run_id}/reviews", 204, **review)
    assert tester.get("/projects/demo/overview")["teams"] == [
        {"name": "Team OEM A", "failures": 2, "open": 1, "last_run": run_id},
        {"name": "Base team", "failures": 1, "open": 1, "last_run": run_id},
    ]


def test_values_over_many_runs(tester, do_run):
    for value in (100, 120, 90):
        do_run(_test("A-1", row="Left", value=value), _test("A-1", row="Right", value=1))
    (trend,) = tester.get("/projects/demo/tests/A-1/trends?row=Left")
    assert (trend["name"], trend["unit"]) == ("start time", "ms")
    assert [p["value"] for p in trend["points"]] == [100, 120, 90]
    history = tester.get("/projects/demo/tests/A-1/history?limit=4")
    assert [h["row"] for h in history] == ["Right", "Left", "Right", "Left"]


def test_coverage_of_requirements(tester, do_run):
    content = {"title": "t", "references": ["REQ-1", "REQ-2"], "steps": [{"wait": "1ms"}]}
    tester.call("PUT", "/projects/demo/tests/X-001", content=content)
    do_run(_test("X-001", "failed", "x", row="a"), _test("X-001", row="b"))
    found = tester.get("/projects/demo/coverage")
    assert [(r["name"], r["link"]) for r in found["references"]] == [
        ("CB-1", "https://alm.example.com/1"),  # said by the customer layer
        ("REQ-1", ""),
        ("REQ-2", ""),
        ("SWR-1", ""),  # the other two are in the file of the project
        ("SWR-2", ""),
    ]
    assert found["references"][1]["tests"][0]["verdict"] == "failed"  # the worst of its rows
    assert found["without"] == [] and found["problem"] == ""


def test_requirements_without_a_test_and_references_of_one_row(tester, do_run):
    content = {"title": "t", "references": ["SWR-1", "SWR-9"], "for_each": "lamps"}
    content |= {"steps": [{"wait": "1ms"}]}
    own = {"lists": {"lamps": [{"name": "left"}, {"name": "right"}]}}
    tester.call("PUT", "/projects/demo/tests/X-001", content=content)
    own["references"] = {"X-001[right]": ["SWR-1", "SWR-9", "SWR-2"]}
    tester.call("PUT", "/projects/demo/data", content=own)
    do_run(_test("X-001", "failed", "x", row="left"), _test("X-001", row="right"))
    found = {r["name"]: r for r in tester.get("/projects/demo/coverage")["references"]}
    first, second = found["SWR-1"], found["SWR-2"]
    assert (first["title"], first["asil"], first["unknown"]) == ("The lamp is on", "B", False)
    assert [(t["row"], t["verdict"]) for t in first["tests"]] == [("", "failed")]
    assert [(t["row"], t["verdict"]) for t in second["tests"]] == [("right", "passed")]
    assert found["SWR-9"]["unknown"] and not found["CB-1"]["unknown"]
    own["references"] = {}
    tester.call("PUT", "/projects/demo/data", content=own, version=1)
    found = {r["name"]: r for r in tester.get("/projects/demo/coverage")["references"]}
    assert found["SWR-2"]["tests"] == []


def test_the_release_criteria_of_a_run(tester, do_run):
    release = {"level": "smoke", "met": False, "criteria": [{"name": "x", "met": False}]}
    run_id = do_run(_test("A-1"), release=release)
    assert tester.get(f"/runs/{run_id}")["release"] == release
    assert tester.get(f"/runs/{run_id}/events")["run"]["release"] == release
    assert "release" not in tester.get("/runs")["items"][0]
    assert tester.get(f"/runs/{do_run(_test('A-1'))}")["release"] is None


def test_filters_and_pages(tester, do_run):
    ids = [do_run(_test("A-1")), do_run(_test("A-1", "failed", "x"))]
    check = tester.call("POST", "/runs", kind="check", bench="sim")["id"]

    def found(query):
        answer = tester.get(f"/runs?{query}")
        return [r["id"] for r in answer["items"]], answer["total"]

    assert found("size=1") == ([check], 3)
    assert found("size=2&page=2") == ([ids[0]], 3)
    assert found("verdict=failed&verdict=error") == ([ids[1]], 1)
    assert found("state=queued&project=demo") == ([check], 1)
    assert found(f"q=%23{ids[0]}")[0] == [ids[0]]
    assert found("q=100%25") == ([], 0)
    assert found("q=tim&kind=pipeline")[1] == 2


def test_only_the_failed_tests_again(tester, do_run, database):
    old = do_run(_test("BASE-001", "failed", "x"), _test("A-2"))
    new = tester.call("POST", f"/runs/{old}/again", only_failed=True)
    assert (new["kind"], new["title"]) == ("try", f"Smoke: failed tests of run {old}")
    with database() as s:
        pipeline = s.get(Run, new["id"]).payload["pipeline"]
        assert pipeline["stages"][0]["steps"][1] == {
            "suite.run": {"level": "smoke", "only": ["BASE-001"]}
        }
        assert s.get(Run, old).payload["pipeline"]["stages"][0]["steps"][1] == {
            "suite.run": "smoke"
        }
    tester.call("POST", f"/runs/{new['id']}/cancel")
    good = do_run(_test("BASE-001"))
    tester.call("POST", f"/runs/{good}/again", 422, only_failed=True)


def test_a_late_result_replaces_the_old_one(tester, do_run, database):
    run_id = do_run(_test("A-1", "failed", "x"))
    with database() as s:
        results.store(s, s.get(Run, run_id), [_test("A-1"), _test("A-2")])
    assert len(tester.get(f"/runs/{run_id}/tests")["tests"]) == 2
    assert len(tester.get(f"/runs/{run_id}/measurements")) == 2


def test_numbers_for_monitoring(tester, do_run):
    do_run(_test("A-1"))
    tester.call("POST", "/runs", kind="check", bench="sim")
    http = TestClient(app)
    assert http.get("/api/ready").json() == {"ok": True}
    answer = http.get("/api/metrics")
    assert "smoke_runs_queued 1\n" in answer.text
    assert 'smoke_runs_finished_total{verdict="passed"} 1\n' in answer.text
    assert answer.headers["x-request-id"]


def test_a_test_in_two_stages_has_the_worse_result(tester, do_run):
    run = do_run(_test("A-1", "failed", "too late"), _test("A-2"), _test("A-1"), _test("A-2"))
    found = tester.get(f"/runs/{run}/tests")["tests"]
    assert [(t["key"], t["verdict"]) for t in found] == [("A-1", "failed"), ("A-2", "passed")]
    assert tester.get("/runs")["items"][0]["unreviewed"] == 1


def test_reviews_only_for_failures(tester, do_run, database):
    run_id = do_run(_test("A-1"))
    with database() as s, pytest.raises(ServiceError, match="has not failed"):
        run = s.get(Run, run_id)
        ids = [t["id"] for t in tester.get(f"/runs/{run_id}/tests")["tests"]]
        results.review(s, None, run, ids, "software", "", "")


def test_a_mistake_of_the_server_can_be_found_in_the_log(monkeypatch, caplog):
    monkeypatch.setattr("app.main.observe.metrics", lambda *_: 1 / 0)
    answer = TestClient(app).get("/api/metrics")
    number = answer.headers["x-request-id"]
    assert (answer.status_code, number in answer.json()["detail"]) == (500, True)
    assert number in caplog.text and "ZeroDivisionError" in caplog.text


def test_overview_counts_each_component_in_each_run(tester, do_run):
    first = do_run(_test("A-1"), _test("A-2", "error", "x"), _test("B-1"))
    second = do_run(_test("A-1"), _test("A-2"), _test("B-1", "not set up", "y"))
    found = {c["name"]: c["runs"] for c in tester.get("/projects/demo/overview")["components"]}
    assert found == {"A": {str(first): [1, 1], str(second): [2, 0]}, "B": {str(first): [1, 0]}}


def test_what_the_benches_have_done(tester, viewer, do_run, pipeline, database):
    first = do_run(_test("A-1"))
    second = do_run(_test("A-1", "failed", "x"))
    for run_id, days in ((first, 3), (second, 0)):
        with database() as s:
            run = s.get(Run, run_id)
            run.finished_at -= timedelta(days=days)
            run.started_at = run.finished_at - timedelta(seconds=60)
    running = tester.call("POST", "/runs", pipeline_id=pipeline)["id"]
    with database() as s:
        runs.lease(s, "sim", INFO)
    waiting = tester.call("POST", "/runs", pipeline_id=pipeline, bench="sim")["id"]

    found = viewer.get("/benches/activity")
    assert [(r["id"], r["verdict"]) for r in found["benches"]["sim"]] == [
        (second, "failed"),
        (running, None),
    ]
    assert [(r["id"], r["bench_wanted"]) for r in found["waiting"]] == [(waiting, "sim")]
    assert len(viewer.get("/benches/activity?hours=100")["benches"]["sim"]) == 3
    viewer.get("/benches/activity?hours=0", 422)

    bench = next(b for b in viewer.get("/benches") if b["name"] == "sim")
    assert (bench["run"]["id"], bench["run"]["usual"]) == (running, 60)
    assert viewer.get(f"/runs/{running}")["usual"] == 60
    (one,) = viewer.get("/pipelines?project=demo")
    assert [r["id"] for r in one["recent"]] == [first, second, running, waiting]
    assert one["last_run"]["id"] == waiting
