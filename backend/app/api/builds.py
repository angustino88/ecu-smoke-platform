import re
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import jobs
from app.api.deps import Db, Tester, Viewer
from app.api.files import receive, safe_name
from app.models import Build, BuildFile, Run
from app.services import assets, builds, runs
from app.services.audit import note
from app.services.errors import Conflict, NotFound

router = APIRouter(prefix="/builds", tags=["builds"])


def _build(build: Build, used: int = 0) -> dict:
    names = ("id", "project", "version", "note", "complete", "variables", "created_by")
    return {name: getattr(build, name) for name in (*names, "created_at")} | {
        "files": [
            {"id": f.id, "name": f.name, "kind": f.kind, "size": f.size, "sha256": f.sha256}
            for f in build.files
        ],
        "runs": used,
    }


def _find(s, id: int) -> Build:
    build = s.get(Build, id)
    if not build:
        raise NotFound("This build does not exist.")
    return build


@router.get("")
def all_builds(_: Viewer, s: Db, project: str) -> list[dict]:
    found = select(Build).filter_by(project=project).order_by(Build.id.desc()).limit(200)
    counts = dict(s.execute(select(Run.build_id, func.count()).group_by(Run.build_id)).all())
    return [_build(b, counts.get(b.id, 0)) for b in s.scalars(found)]


class NewBuild(BaseModel):
    project: str
    version: str = Field(min_length=1, max_length=80)
    note: str = Field("", max_length=500)


@router.post("")
def create(body: NewBuild, user: Tester, s: Db) -> dict:
    assets.project_file(assets.current(s), body.project)
    build = Build(**body.model_dump(), created_by=user.name, files=[])
    s.add(build)
    s.commit()
    return _build(build)


@router.put("/{id}/files/{name}")
async def upload(
    id: int,
    name: str,
    request: Request,
    user: Tester,
    s: Db,
    kind: Annotated[str, Query(pattern=r"^[a-z][a-z0-9_]{0,29}$")],
) -> dict:
    """`kind` is how a flash profile calls the file: $elf"""
    build = await run_in_threadpool(_find, s, id)
    if build.complete:
        raise Conflict("The upload of this build has ended.")
    if kind == "sw_version" or any(f.kind == kind or f.name == name for f in build.files):
        raise Conflict(f"This build already has {name} or a file that is called ${kind}.")
    size, digest = await receive(request, builds.folder(id) / safe_name(name))
    build.files.append(BuildFile(name=name, kind=kind, size=size, sha256=digest))
    await run_in_threadpool(s.commit)
    return _build(build)


@router.post("/{id}/complete")
def complete(id: int, user: Tester, s: Db) -> dict:
    """From now on the build never changes. Pipelines that wait for a new build start."""
    build = _find(s, id)
    if build.complete:
        return _build(build)
    if not build.files:
        raise HTTPException(422, "Upload at least one file.")
    build.complete = True
    note(s, user, "uploaded build", f"{build.project} {build.version}")
    s.flush()
    runs.on_build(s, build)
    s.commit()
    jobs.send(jobs.index_build, build.id)
    return _build(build)


@router.get("/{id}/files/{name}")
def download(id: int, name: str, _: Viewer, s: Db) -> FileResponse:
    file = next((f for f in _find(s, id).files if f.name == name), None)
    if not file:
        raise NotFound("This file does not exist.")
    return FileResponse(builds.folder(id) / file.name, filename=re.sub(r"[^\w.-]", "_", file.name))


@router.delete("/{id}", status_code=204)
def remove(id: int, user: Tester, s: Db) -> None:
    build = _find(s, id)
    if s.scalar(select(func.count()).where(Run.build_id == id, Run.state != "finished")):
        raise Conflict("A run still uses this build.")
    note(s, user, "deleted build", f"{build.project} {build.version}")
    builds.remove(s, build)
