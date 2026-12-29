"""Projects, their tests and their data"""

from typing import Any, Literal

from ecu_smoke.engine.plan import PlannedTest
from ecu_smoke.report.spec import document, rows
from ecu_smoke.spec import explain
from ecu_smoke.spec.adjust import adjusted
from ecu_smoke.spec.links import link
from ecu_smoke.spec.models import TestCase
from ecu_smoke.spec.usage import hints
from ecu_smoke.steps import steps
from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import Db, Tester, Viewer
from app.models import Build, Document, Revision, Run, RunTest
from app.services import assets, builds, documents
from app.services.errors import NotFound

router = APIRouter(tags=["projects"])
PARTS = ("values", "lists", "skip", "adjust", "references")  # that the page Project data edits


class Content(BaseModel):
    content: dict[str, Any]
    version: int | None = None  # that was edited. Empty: new


@router.get("/steps")
def all_steps(_: Viewer) -> list[dict]:
    return [
        {
            "name": name,
            "about": " ".join((cls.__doc__ or "").split()),
            "short": cls.short,
            "schema": cls.model_json_schema(),
        }
        for name, cls in sorted(steps().items())
    ]


@router.get("/projects")
def projects(_: Viewer, s: Db) -> dict:
    snapshot = assets.current(s)
    # An older server has loaded this commit, and the next sync adds what it did not know.
    empty: dict[str, Any] = {"layers": [], "components": {}}
    return {
        "projects": [{"name": n, **empty, **p} for n, p in snapshot.content["projects"].items()],
        "platform": snapshot.content["platform"],
        "problems": snapshot.content["problems"],
        "commit": snapshot.id,
        "synced_at": snapshot.synced_at,
    }


# ---- Tests


def _links(references: list[str], links: dict[str, str]) -> dict[str, str]:
    return {name: url for name in references if (url := link(name, links))}


def _planned(planned: PlannedTest) -> dict:
    return {
        "key": planned.key,
        "id": planned.test.id,
        "row": planned.row,
        "title": planned.test.title,
        "component": planned.test.component,
        "level": planned.test.level,
        "status": planned.status,
        "reason": planned.reason,
        "references": planned.test.references,
        "tags": planned.test.tags,
        "owner": planned.test.owner,
        "layer": planned.layer,
        "adjusted": planned.adjusted,
    }


@router.get("/projects/{project}/tests")
def tests(project: str, _: Viewer, s: Db) -> list[dict]:
    return [_planned(p) for p in documents.planner(s, assets.current(s), project).plan()]


@router.get("/projects/{project}/specification", response_class=HTMLResponse)
def specification(project: str, _: Viewer, s: Db) -> HTMLResponse:
    """All tests in words, as one page to print or to send"""
    planner = documents.planner(s, assets.current(s), project)
    policy = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    page = document(planner.tests, planner.project)
    return HTMLResponse(page, headers={"Content-Security-Policy": policy})


def as_written(test: TestCase) -> dict[str, Any]:
    """As in the test file, so that it can be edited"""
    content = test.model_dump(exclude_unset=True, exclude={"timeout"})
    if "timeout" in test.model_fields_set:
        content["timeout"] = f"{test.timeout:g}s"
    return content


@router.get("/projects/{project}/tests/{name}")
def test(project: str, name: str, _: Viewer, s: Db) -> dict:
    planner = documents.planner(s, assets.current(s), project)
    if name not in planner.tests.tests:
        raise NotFound(f"There is no test {name}.")
    found, own = planner.tests.tests[name], planner.project.own
    saved = documents.find(s, "test", project, name)
    results = planner.plan(only=[name])
    references = adjusted(found, planner.project).test.references
    parts = [("before", planner.tests.before.get(name, []) + found.setup), ("steps", found.steps)]
    parts += [("after", found.teardown)]
    return {
        "content": as_written(found),
        "layer": planner.tests.layer[name],
        "team": found.owner or planner.tests.team(name),
        "version": saved.version if saved else None,
        "changed_by": saved.changed_by if saved else None,
        "changed_at": saved.changed_at if saved else None,
        "values": explain.used_by(planner.tests, found, planner.project),
        "adjusted": adjusted(found, planner.project).reasons,
        "own": {part: (own.get(part) or {}).get(name) for part in ("adjust", "skip", "references")},
        "replaced_by": planner.tests.replaced.get(name),
        "references": references,
        "links": _links(references, planner.project.reference_links),
        "specification": [
            {"part": part, "place": place, "action": text, "expected": expected}
            for part, raw in parts
            for place, text, expected in rows(planner.tests, raw)
        ],
        "results": [_planned(p) for p in results],
    }


@router.put("/projects/{project}/tests/{name}")
def save_test(project: str, name: str, body: Content, user: Tester, s: Db) -> dict:
    content = body.content | {"id": name}
    planned = documents.check_test(s, user, project, content)
    saved = documents.save(s, user, "test", project, name, content, body.version)
    s.commit()
    return {"version": saved.version, "results": [_planned(p) for p in planned]}


@router.delete("/projects/{project}/tests/{name}", status_code=204)
def remove_test(project: str, name: str, user: Tester, s: Db) -> None:
    saved = documents.find(s, "test", project, name)
    if not saved:
        raise NotFound("Only tests from the web page can be deleted here.")
    documents.remove(s, user, saved)
    s.commit()


class Check(BaseModel):
    kind: Literal["test", "pipeline", "data"]
    content: dict[str, Any]


@router.post("/projects/{project}/check")
def check(project: str, body: Check, user: Tester, s: Db) -> list[dict]:
    """The same check as before saving, while a person still types"""
    if body.kind == "pipeline":
        planned = documents.check_pipeline(s, user, project, body.content)
        return [
            {"key": p.stage.name, "status": p.status, "reason": p.reason, "needs": sorted(p.needs)}
            for p in planned
        ]
    checker = documents.check_test if body.kind == "test" else documents.check_data
    return [_planned(p) for p in checker(s, user, project, body.content)]


# ---- Data


@router.get("/projects/{project}/data")
def data(project: str, _: Viewer, s: Db) -> dict:
    planner = documents.planner(s, assets.current(s), project)
    saved = documents.find(s, "data", project, documents.DATA)
    found, current = planner.tests, planner.project
    return {
        # Only what the project says itself. What its layers say is in `values` and `lists`.
        "content": {part: current.own.get(part) or {} for part in PARTS},
        "version": saved.version if saved else None,
        "changed_by": saved.changed_by if saved else None,
        "changed_at": saved.changed_at if saved else None,
        "layers": explain.layers(found, current),
        "values": explain.values(found, current),
        "lists": explain.lists(found, current),
        "changes": explain.changes(found, current),
        "hints": hints(found, current),
        "writable": current.writable.model_dump(),
    }


@router.put("/projects/{project}/data")
def save_data(project: str, body: Content, user: Tester, s: Db) -> dict:
    planned = documents.check_data(s, user, project, body.content)
    saved = documents.save(s, user, "data", project, documents.DATA, body.content, body.version)
    s.commit()
    return {"version": saved.version, "results": [_planned(p) for p in planned]}


@router.delete("/projects/{project}/data", status_code=204)
def remove_data(project: str, user: Tester, s: Db) -> None:
    """The project file counts again."""
    saved = documents.find(s, "data", project, documents.DATA)
    if saved:
        documents.remove(s, user, saved)
        s.commit()


# ---- Help for typing


@router.get("/projects/{project}/names")
def names(project: str, _: Viewer, s: Db, q: str = Query("", max_length=100)) -> dict:
    """Names for the fields of a step"""
    snapshot = assets.current(s)
    planner = documents.planner(s, snapshot, project)
    newest = select(func.max(Build.id)).filter_by(project=project, complete=True)
    build_id = s.scalar(newest)
    wanted = q.lower()
    signals = {
        message.name: [signal.name for signal in message.signals]
        for database in planner.databases.values()
        for message in (*database.sent, *database.received)
    }
    capabilities = {c for b in snapshot.content["benches"].values() for c in b["capabilities"]}
    of = lambda kind: sorted(c.split(":", 1)[1] for c in capabilities if c.startswith(kind))  # noqa: E731
    return {
        "variables": builds.search(build_id, q) if build_id and wanted else [],
        "messages": signals,
        "rails": of("rail:"),
        "lines": of("line:"),
        "hosts": of("remote:"),
        "buses": sorted(planner.databases),
        "commands": sorted(planner.project.commands),
        "profiles": sorted(planner.project.flash),
        "blocks": {n: b.inputs for n, b in planner.tests.blocks.items()},
        "values": sorted({*planner.project.values, *planner.tests.parameters}),
        "lists": sorted(planner.project.lists),
        "components": sorted({t.component for t in planner.tests.tests.values()}),
    }


# ---- History


@router.get("/projects/{project}/history")
def history(project: str, _: Viewer, s: Db, runs: int = Query(20, ge=1, le=100)) -> dict:
    """The last results of each test. Some change although the software is the same."""
    newest = (
        select(Run)
        .where(Run.project == project, Run.kind == "pipeline", Run.state == "finished")
        .where(select(RunTest.id).where(RunTest.run_id == Run.id).exists())
        .order_by(Run.id.desc())
        .limit(runs)
    )
    found = list(reversed(list(s.scalars(newest))))
    tests: dict[str, dict] = {}
    for t in s.scalars(select(RunTest).where(RunTest.run_id.in_([r.id for r in found]))):
        key = f"{t.test}[{t.row}]" if t.row else t.test
        entry = tests.setdefault(key, {"key": key, "component": t.component, "verdicts": {}})
        entry["title"] = t.title
        entry["verdicts"][t.run_id] = t.verdict
    return {
        "runs": [
            {"id": r.id, "build": r.build_version, "verdict": r.verdict, "at": r.finished_at}
            for r in found
        ],
        "tests": sorted(tests.values(), key=lambda t: t["key"]),
    }


@router.get("/documents/{kind}/{project}/{name}/versions")
def versions(kind: str, project: str, name: str, _: Viewer, s: Db) -> list[dict]:
    saved = s.scalar(select(Document).filter_by(kind=kind, project=project, name=name))
    if not saved:
        return []
    found = select(Revision).filter_by(document_id=saved.id).order_by(Revision.version.desc())
    return [
        {"version": r.version, "by": r.changed_by, "at": r.changed_at, "content": r.content}
        for r in s.scalars(found.limit(100))
    ]
