from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import Db, Tester, Viewer
from app.api.projects import Content
from app.models import Run, Schedule, utcnow
from app.services import assets, documents
from app.services.audit import note
from app.services.errors import NotFound
from app.services.schedules import next_time

router = APIRouter(tags=["pipelines"])


def _schedule(schedule: Schedule) -> dict:
    names = ("id", "kind", "cron", "timezone", "bench", "variables", "enabled", "next_at")
    return {name: getattr(schedule, name) for name in (*names, "problem", "created_by")}


@router.get("/pipelines")
def pipelines(_: Viewer, s: Db, project: str | None = None) -> list[dict]:
    found = documents.all_of(s, "pipeline", project)
    place = func.row_number().over(partition_by=Run.pipeline_id, order_by=Run.id.desc())
    ranked = (
        select(Run.id, Run.pipeline_id, Run.state, Run.verdict, place.label("place"))
        .where(Run.kind == "pipeline", Run.pipeline_id.in_([d.id for d in found]))
        .subquery()
    )
    recent: dict[int, list[dict]] = {}  # oldest first
    for r in s.execute(select(ranked).where(ranked.c.place <= 12).order_by(ranked.c.id)):
        one = {"id": r.id, "state": r.state, "verdict": r.verdict}
        recent.setdefault(r.pipeline_id, []).append(one)
    schedules: dict[int, list[dict]] = {}
    for schedule in s.scalars(select(Schedule).order_by(Schedule.id)):
        schedules.setdefault(schedule.pipeline_id, []).append(_schedule(schedule))
    return [
        {
            "id": d.id,
            "project": d.project,
            "name": d.name,
            "version": d.version,
            "content": d.content,
            "changed_by": d.changed_by,
            "changed_at": d.changed_at,
            "schedules": schedules.get(d.id, []),
            "last_run": recent[d.id][-1] if d.id in recent else None,
            "recent": recent.get(d.id, []),
        }
        for d in found
    ]


@router.put("/projects/{project}/pipelines/{name}")
def save(project: str, name: str, body: Content, user: Tester, s: Db) -> dict:
    assets.project_file(assets.current(s), project)
    documents.check_pipeline(s, user, project, body.content)
    document = documents.save(s, user, "pipeline", project, name, body.content, body.version)
    s.commit()
    return {"id": document.id, "version": document.version}


@router.delete("/pipelines/{id}", status_code=204)
def remove(id: int, user: Tester, s: Db) -> None:
    documents.remove(s, user, documents.get(s, "pipeline", id))
    s.query(Schedule).filter_by(pipeline_id=id).delete()
    s.commit()


class NewSchedule(BaseModel):
    kind: Literal["time", "build"]
    cron: str = Field("", max_length=100)
    timezone: str = Field("UTC", max_length=60)
    bench: str | None = None
    variables: dict[str, Any] = {}
    enabled: bool = True


@router.post("/pipelines/{id}/schedules")
def add_schedule(id: int, body: NewSchedule, user: Tester, s: Db) -> dict:
    pipeline = documents.get(s, "pipeline", id)
    schedule = Schedule(pipeline_id=id, created_by=user.name)
    _fill(schedule, body)
    s.add(schedule)
    note(s, user, "added schedule", f"{pipeline.project}/{pipeline.name}")
    s.commit()
    return _schedule(schedule)


@router.put("/schedules/{id}")
def change_schedule(id: int, body: NewSchedule, user: Tester, s: Db) -> dict:
    schedule = _find(s, id)
    _fill(schedule, body)
    note(s, user, "changed schedule", str(id))
    s.commit()
    return _schedule(schedule)


@router.delete("/schedules/{id}", status_code=204)
def remove_schedule(id: int, user: Tester, s: Db) -> None:
    s.delete(_find(s, id))
    note(s, user, "deleted schedule", str(id))
    s.commit()


def _find(s, id: int) -> Schedule:
    schedule = s.get(Schedule, id)
    if not schedule:
        raise NotFound("This schedule does not exist.")
    return schedule


def _fill(schedule: Schedule, body: NewSchedule) -> None:
    for name, value in body.model_dump().items():
        setattr(schedule, name, value)
    timed = body.kind == "time"
    schedule.next_at = next_time(body.cron, body.timezone, utcnow()) if timed else None
    schedule.problem = ""
