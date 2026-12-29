"""Results of tests over many runs, and what people think about them"""

from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import Db, Tester, Viewer
from app.models import Run
from app.services import assets, results, runs

router = APIRouter(tags=["results"])


def _against(s, run: Run, id: int | None) -> Run | None:
    return runs.find(s, id) if id else results.before(s, run)


@router.get("/runs/{id}/tests")
def tests(id: int, _: Viewer, s: Db, against: int | None = None) -> dict:
    """Without `against`, the run is compared with the one before it of the same pipeline."""
    run = runs.find(s, id)
    return results.of_run(s, run, _against(s, run, against))


@router.get("/runs/{id}/measurements")
def measurements(id: int, _: Viewer, s: Db, against: int | None = None) -> list[dict]:
    run = runs.find(s, id)
    return results.measurements(s, run, _against(s, run, against))


class NewReview(BaseModel):
    tests: list[int] = Field(min_length=1, max_length=500)
    cause: Literal["software", "test", "bench", "none"]
    comment: str = Field("", max_length=2000)
    ticket: str = Field("", max_length=300)


@router.post("/runs/{id}/reviews", status_code=204)
def review(id: int, body: NewReview, user: Tester, s: Db) -> None:
    run = runs.find(s, id)
    results.review(s, user, run, body.tests, body.cause, body.comment.strip(), body.ticket.strip())
    s.commit()


@router.get("/projects/{project}/overview")
def overview(project: str, _: Viewer, s: Db, days: int = Query(14, ge=1, le=90)) -> dict:
    assets.project_file(assets.current(s), project)
    return results.overview(s, project, days)


@router.get("/projects/{project}/tests/{name}/history")
def history(
    project: str, name: str, _: Viewer, s: Db, limit: int = Query(50, ge=1, le=500)
) -> list[dict]:
    return results.history(s, project, name, limit)


@router.get("/projects/{project}/tests/{name}/trends")
def trends(
    project: str,
    name: str,
    _: Viewer,
    s: Db,
    row: str = "",
    limit: int = Query(50, ge=2, le=500),
) -> list[dict]:
    return results.trends(s, project, name, row, limit)


@router.get("/projects/{project}/coverage")
def coverage(project: str, _: Viewer, s: Db) -> dict:
    return results.coverage(s, project)
