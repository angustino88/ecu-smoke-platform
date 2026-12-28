"""For the agents on the bench PCs. An agent always starts the conversation, so its PC needs no open
port. The token of a bench only gets runs. All else needs the token of the run."""

import asyncio
import time
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import AgentBench, AgentRun, Db, bearer
from app.api.files import receive, safe_name
from app.core.db import session_scope
from app.models import Bench, BuildFile, Run, utcnow
from app.services import assets, builds, runs
from app.services.audit import note
from app.services.auth import hash_of

router = APIRouter(prefix="/agent", tags=["agent"])
WAIT = 20.0  # seconds that a request stays open without a run


class Registration(BaseModel):
    system: str = Field("", max_length=100)


@router.post("/register")
def register(body: Registration, s: Db, token: Annotated[str, Depends(bearer)]) -> dict:
    import secrets

    bench = s.scalar(select(Bench).filter_by(register_hash=token).with_for_update())
    if not bench or bench.register_until < utcnow():
        raise HTTPException(401, "This token was already used or is too old. Make a new one.")
    new = secrets.token_urlsafe(32)
    bench.token_hash, bench.register_hash = hash_of(new), None
    note(s, "Agent", f"registered with {body.system}", bench.name)
    s.commit()
    return {"bench": bench.name, "token": new}


class Info(BaseModel):
    agent: str = Field(max_length=100)
    framework: str = Field(max_length=100)
    system: str = Field(max_length=200)


def _lease(bench: str, info: dict[str, Any]) -> dict[str, Any] | None:
    with session_scope() as s:
        found = runs.lease(s, bench, info)
        if not found:
            return None
        run, token = found
        return run.payload | {"run": run.id, "bench": bench, "token": token}


@router.post("/lease", response_model=None)
async def lease(body: Info, bench: AgentBench, request: Request) -> dict | Response:
    end = time.monotonic() + WAIT
    while True:
        # Not started for an agent that has gone: it would never know about its run
        if await request.is_disconnected():
            return Response(status_code=204)
        if found := await run_in_threadpool(_lease, bench, body.model_dump()):
            return found
        if time.monotonic() > end:
            return Response(status_code=204)
        await asyncio.sleep(1)


class Event(BaseModel):
    number: int = Field(ge=1)
    kind: str = Field(max_length=20)
    at: datetime
    data: dict[str, Any]


class Events(BaseModel):
    events: list[Event] = Field(max_length=500)


@router.post("/runs/{run_id}/events")
def events(body: Events, run: AgentRun, s: Db) -> dict:
    runs.add_events(s, run, [e.model_dump() for e in body.events])
    reply = {
        "last": run.last_event,
        "cancel": run.canceled_by is not None or run.lost,
        "answers": runs.answers(s, run),
    }
    s.commit()
    return reply


@router.get("/runs/{run_id}/assets")
def load_assets(run: AgentRun) -> FileResponse:
    return FileResponse(assets.folder() / f"{run.snapshot_id}.tar.gz")


@router.get("/runs/{run_id}/build/{file_id}")
def load_build(file_id: int, run: AgentRun, s: Db) -> FileResponse:
    file = s.get(BuildFile, file_id)
    if not file or file.build_id != run.build_id:
        raise HTTPException(404, "This file does not belong to the run.")
    return FileResponse(builds.folder(file.build_id) / file.name)


@router.put("/runs/{run_id}/files/{name}", status_code=204)
async def upload(name: str, run_id: int, request: Request, token: Annotated[str, Depends(bearer)]):
    # Without a transaction during the upload: a bus log can take minutes
    def allowed() -> bool:
        with session_scope() as s:
            query = select(Run).filter_by(id=run_id, token_hash=token)
            run = s.scalar(query)
            return bool(run and (run.state == "running" or run.lost))

    def save(size: int) -> None:
        with session_scope() as s:
            run = s.get(Run, run_id, with_for_update=True)
            run.files[name] = size
            flag_modified(run, "files")
            run.last_contact = utcnow()

    if not await run_in_threadpool(allowed):
        raise HTTPException(404, "This run has ended or does not belong to this agent.")
    size, _ = await receive(request, runs.folder(run_id) / safe_name(name))
    await run_in_threadpool(save, size)


class Outcome(BaseModel):
    verdict: str = Field(max_length=12)
    reason: str = Field("", max_length=20_000)
    counts: dict[str, int] = {}
    tests: list[dict[str, Any]] = []
    devices: dict[str, str] = {}
    unsafe: bool = False


@router.post("/runs/{run_id}/finish", status_code=204)
def finish(body: Outcome, run: AgentRun, s: Db) -> None:
    runs.finish(s, run, body.model_dump())
    s.commit()
