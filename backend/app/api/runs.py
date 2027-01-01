from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from app.api.deps import Db, Tester, Viewer
from app.models import Build, Question, Run, RunEvent, RunTest
from app.services import documents, runs
from app.services.errors import NotFound
from app.services.results import BAD

router = APIRouter(prefix="/runs", tags=["runs"])


def summary(run: Run) -> dict:
    names = ("id", "kind", "project", "title", "pipeline_id", "pipeline_version", "build_id")
    names += ("build_version", "trigger", "created_by", "created_at", "bench_wanted", "bench")
    names += ("state", "started_at", "finished_at", "last_contact", "canceled_by", "verdict")
    return {name: getattr(run, name) for name in (*names, "reason", "counts", "files")} | {
        "assets": run.snapshot_id
    }


def whole(run: Run) -> dict:
    """With what only the page of this run shows"""
    return summary(run) | {"release": run.release}


@router.get("")
def all_runs(
    _: Viewer,
    s: Db,
    project: str | None = None,
    pipeline: int | None = None,
    bench: str | None = None,
    build: int | None = None,
    state: Literal["queued", "running", "finished"] | None = None,
    verdict: Annotated[list[str] | None, Query()] = None,
    trigger: Literal["person", "time", "build"] | None = None,
    kind: Literal["pipeline", "try", "check"] | None = None,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=200),
) -> dict:
    """`q` looks into title, build, person and number."""
    filters = {"pipeline_id": pipeline, "bench": bench, "build_id": build, "state": state}
    filters |= {"trigger": trigger, "kind": kind}
    query = select(Run).filter_by(**{k: v for k, v in filters.items() if v is not None})
    if project:  # a check of a bench belongs to no project, so everybody sees it
        query = query.where(Run.project.in_([project, ""]))
    if verdict:
        query = query.where(Run.verdict.in_(verdict))
    if q := q.strip():
        texts = (Run.title, Run.build_version, Run.created_by, Run.bench)
        match = or_(*(text.icontains(q, autoescape=True) for text in texts))
        number = q.lstrip("#")
        query = query.where(match | (Run.id == int(number)) if _is_id(number) else match)
    total = s.scalar(select(func.count()).select_from(query.subquery()))
    found = list(s.scalars(query.order_by(Run.id.desc()).limit(size).offset((page - 1) * size)))
    unreviewed = dict(
        s.execute(
            select(RunTest.run_id, func.count())
            .where(RunTest.run_id.in_([r.id for r in found]), RunTest.verdict.in_(BAD))
            .where(RunTest.cause.is_(None))
            .group_by(RunTest.run_id)
        ).all()
    )
    items = [summary(r) | {"unreviewed": unreviewed.get(r.id, 0)} for r in found]
    return {"items": items, "total": total}


def _is_id(text: str) -> bool:
    return text.isascii() and text.isdigit() and int(text) < 2**31


@router.get("/questions")
def open_questions(_: Viewer, s: Db) -> list[dict]:
    """Of all runs, so that every page can show that somebody is needed"""
    query = (
        select(Question, Run.title, Run.bench)
        .join(Run, Run.id == Question.run_id)
        .where(Question.yes.is_(None), Question.closed.is_(False), Run.state == "running")
    )
    return [_question(q) | {"title": title, "bench": bench} for q, title, bench in s.execute(query)]


def _question(question: Question) -> dict:
    return {
        "run": question.run_id,
        "name": question.name,
        "message": question.message,
        "until": question.until,
    }


class NewRun(BaseModel):
    kind: Literal["pipeline", "try", "check"] = "pipeline"
    project: str = ""
    pipeline_id: int | None = None
    steps: list[Any] | None = None
    test: dict[str, Any] | None = None  # as it is in the editor, also if it is not saved
    build_id: int | None = None
    bench: str | None = None
    variables: dict[str, Any] = {}


@router.post("")
def start(body: NewRun, user: Tester, s: Db) -> dict:
    pipeline = documents.get(s, "pipeline", body.pipeline_id) if body.pipeline_id else None
    if body.kind == "pipeline" and not pipeline:
        raise NotFound("Choose a pipeline.")
    build = s.get(Build, body.build_id) if body.build_id else None
    if body.build_id and not build:
        raise NotFound("This build does not exist.")
    run = runs.create(
        s,
        user,
        project=body.project,
        kind=body.kind,
        pipeline=pipeline,
        steps=body.steps,
        test=body.test,
        build=build,
        bench=body.bench,
        variables=body.variables,
    )
    s.commit()
    return summary(run)


@router.get("/{id}")
def one(id: int, _: Viewer, s: Db) -> dict:
    run = runs.find(s, id)
    pipeline = run.payload.get("pipeline") or {"stages": []}
    return whole(run) | {
        "stages": [stage["name"] for stage in pipeline["stages"]],
        "variables": (pipeline.get("variables") or {}) | run.payload["variables"],
        "usual": runs.usual(s, run),
    }


@router.get("/{id}/events")
def events(id: int, _: Viewer, s: Db, after: int = 0) -> dict:
    """Everything that is new since `after`. The page asks once a second while the run goes on."""
    run = runs.find(s, id)
    query = select(RunEvent).where(RunEvent.run_id == id, RunEvent.number > after)
    found = list(s.scalars(query.order_by(RunEvent.number).limit(2000)))
    open_ones = select(Question).filter_by(run_id=id, closed=False).where(Question.yes.is_(None))
    return {
        "run": whole(run),
        "events": [{"number": e.number, "kind": e.kind, "at": e.at, "data": e.data} for e in found],
        "more": len(found) == 2000,
        "questions": [_question(q) for q in s.scalars(open_ones)] if run.state == "running" else [],
    }


@router.post("/{id}/cancel")
def cancel(id: int, user: Tester, s: Db) -> dict:
    run = runs.find(s, id)
    s.refresh(run, with_for_update=True)
    runs.cancel(s, user, run)
    s.commit()
    return summary(run)


class Again(BaseModel):
    only_failed: bool = False


@router.post("/{id}/again")
def again(id: int, user: Tester, s: Db, body: Again | None = None) -> dict:
    run = runs.again(s, user, runs.find(s, id), bool(body and body.only_failed))
    s.commit()
    return summary(run)


class Answer(BaseModel):
    yes: bool


@router.post("/{id}/questions/{name}", status_code=204)
def answer(id: int, name: str, body: Answer, user: Tester, s: Db) -> None:
    runs.answer(s, user, runs.find(s, id), name, body.yes)
    s.commit()


@router.get("/{id}/files/{name}")
def file(id: int, name: str, _: Viewer, s: Db) -> FileResponse:
    if name not in runs.find(s, id).files:
        raise NotFound("This file does not exist or was already deleted.")
    path = runs.folder(id) / name
    if name.endswith(".html"):
        # Texts of the ECU and of programs are in there, so it can do nothing in this website.
        policy = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
        return FileResponse(path, headers={"Content-Security-Policy": policy})
    return FileResponse(path, filename=f"run-{id}-{name}")
