import secrets
from datetime import timedelta

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Admin, Db, Tester, Viewer
from app.models import Bench, Run, User, utcnow
from app.services import assets, runs
from app.services.audit import note
from app.services.auth import hash_of
from app.services.errors import Conflict, NotFound

router = APIRouter(prefix="/benches", tags=["benches"])


@router.get("")
def benches(_: Viewer, s: Db) -> list[dict]:
    known = assets.current(s).content["benches"]
    running = {r.bench: r for r in s.scalars(select(Run).filter_by(state="running"))}
    people = {u.id: u.name for u in s.scalars(select(User))}
    now, result = utcnow(), []
    for bench in s.scalars(select(Bench).order_by(Bench.name)):
        if bench.name not in known:
            continue
        run = running.get(bench.name)
        booked = bench.booked_until and bench.booked_until > now
        result.append(
            {
                "name": bench.name,
                **{k: known[bench.name][k] for k in ("title", "simulated", "capabilities")},
                "registered": bench.token_hash is not None,
                "online": bool(bench.last_seen and now - bench.last_seen < runs.ONLINE),
                "last_seen": bench.last_seen,
                "info": bench.info,
                "devices": bench.devices,
                "checked_at": bench.checked_at,
                "blocked": bench.blocked,
                "booked_by": people.get(bench.booked_by) if booked else None,
                "booked_until": bench.booked_until if booked else None,
                "run": {
                    "id": run.id,
                    "title": run.title,
                    "started_at": run.started_at,
                    "usual": runs.usual(s, run),
                }
                if run
                else None,
            }
        )
    return result


@router.get("/activity")
def activity(_: Viewer, s: Db, hours: int = Query(24, ge=1, le=24 * 14)) -> dict:
    now = utcnow()
    since = now - timedelta(hours=hours)
    return {"since": since, "until": now} | runs.activity(s, since)


def _find(s, name: str) -> Bench:
    bench = s.get(Bench, name, with_for_update=True)
    if not bench:
        raise NotFound(f"There is no bench {name}.")
    return bench


@router.post("/{name}/token")
def token(name: str, user: Admin, s: Db) -> dict:
    """For the first start of an agent. The old agent of this bench loses its access."""
    bench = _find(s, name)
    new = secrets.token_urlsafe(24)
    bench.register_hash, bench.register_until = hash_of(new), utcnow() + timedelta(hours=1)
    note(s, user, "made a token for", name)
    s.commit()
    return {"token": new, "until": bench.register_until}


class Booking(BaseModel):
    hours: float = Field(gt=0, le=72)


@router.post("/{name}/booking", status_code=204)
def book(name: str, body: Booking, user: Tester, s: Db) -> None:
    """Only the runs of this person start on the bench. A run that goes on is not stopped."""
    bench = _find(s, name)
    if bench.booked_until and bench.booked_until > utcnow() and bench.booked_by != user.id:
        raise Conflict("Somebody else has booked this bench.")
    bench.booked_by, bench.booked_until = user.id, utcnow() + timedelta(hours=body.hours)
    note(s, user, f"booked for {body.hours:g} hours", name)
    s.commit()


@router.delete("/{name}/booking", status_code=204)
def release(name: str, user: Tester, s: Db) -> None:
    bench = _find(s, name)
    if bench.booked_by != user.id and user.role != "admin":
        raise Conflict("Only an administrator can end the booking of somebody else.")
    bench.booked_by = bench.booked_until = None
    note(s, user, "ended the booking of", name)
    s.commit()


class Block(BaseModel):
    reason: str = Field("", max_length=300)  # empty: free again


@router.put("/{name}/block", status_code=204)
def block(name: str, body: Block, user: Tester, s: Db) -> None:
    bench = _find(s, name)
    bench.blocked = f"{body.reason} ({user.name})" if body.reason else ""
    note(s, user, "blocked" if body.reason else "freed", name)
    s.commit()
