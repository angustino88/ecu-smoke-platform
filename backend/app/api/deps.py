from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models import Bench, Run, User
from app.services import auth

# "function": the connection is given back before a long download is sent
Db = Annotated[Session, Depends(get_session, scope="function")]


def current_user(request: Request, s: Db) -> User:
    user = auth.user_for(s, request.cookies.get(auth.COOKIE))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


Viewer = Annotated[User, Depends(current_user)]


def _tester(user: Viewer) -> User:
    if user.role not in ("tester", "admin"):
        raise HTTPException(403, "You can only look. Ask an administrator for the role Tester.")
    return user


def _admin(user: Viewer) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only administrators can do this.")
    return user


Tester = Annotated[User, Depends(_tester)]
Admin = Annotated[User, Depends(_admin)]


def same_origin(request: Request) -> None:
    """Other websites must not change anything in the name of a person."""
    origin = request.headers.get("origin")
    if (
        origin
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and urlsplit(origin).netloc != request.headers.get("host")
    ):
        raise HTTPException(403, "This request came from another website.")


# ---- Agents


def bearer(request: Request) -> str:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    if kind != "Bearer" or not token:
        raise HTTPException(401, "A token is missing.")
    return auth.hash_of(token)


def _bench(s: Db, token: Annotated[str, Depends(bearer)]) -> str:
    name = s.scalar(select(Bench.name).filter_by(token_hash=token))
    if not name:
        raise HTTPException(401, "This agent is not registered.")
    return name


def _agent_run(run_id: int, s: Db, token: Annotated[str, Depends(bearer)]) -> Run:
    """The token of a run is only good for this run."""
    run = s.scalar(select(Run).filter_by(id=run_id, token_hash=token).with_for_update())
    if not run or (run.state == "finished" and not run.lost):
        raise HTTPException(404, "This run has ended or does not belong to this agent.")
    return run


AgentBench = Annotated[str, Depends(_bench)]
AgentRun = Annotated[Run, Depends(_agent_run)]
