from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import Admin, Db
from app.core.config import get_settings
from app.models import Audit, Snapshot, User, UserSession
from app.services import assets
from app.services.audit import note
from app.services.errors import Conflict, NotFound

router = APIRouter(prefix="/admin", tags=["administration"])


@router.get("/assets")
def snapshots(_: Admin, s: Db) -> dict:
    found = s.scalars(select(Snapshot).order_by(Snapshot.synced_at.desc()).limit(20))
    settings = get_settings()
    return {
        "repository": settings.assets_repository,
        "branch": settings.assets_branch,
        "snapshots": [
            {
                "commit": x.id,
                "message": x.message,
                "synced_at": x.synced_at,
                "problems": x.content["problems"],
            }
            for x in found
        ],
    }


@router.post("/assets")
def sync(user: Admin, s: Db) -> dict:
    snapshot = assets.sync(s)
    note(s, user, "loaded assets", snapshot.id[:10])
    s.commit()
    return {"commit": snapshot.id, "problems": snapshot.content["problems"]}


@router.get("/people")
def people(_: Admin, s: Db) -> list[dict]:
    names = ("id", "name", "username", "role", "active", "last_login_at")
    found = s.scalars(select(User).order_by(User.name))
    return [{name: getattr(u, name) for name in names} for u in found]


class Person(BaseModel):
    role: Literal["viewer", "tester", "admin"]
    active: bool = True


@router.put("/people/{id}", status_code=204)
def change_person(id: str, body: Person, user: Admin, s: Db) -> None:
    person = s.get(User, id)
    if not person:
        raise NotFound("This person does not exist.")
    if person.id == user.id:
        raise Conflict("Another administrator has to change your own role.")
    person.role, person.active = body.role, body.active
    if not body.active:
        s.query(UserSession).filter_by(user_id=id).delete()
    note(s, user, f"made {'active' if body.active else 'inactive'} {body.role}", person.name)
    s.commit()


@router.get("/audit")
def audit(_: Admin, s: Db, limit: int = Query(200, ge=1, le=1000)) -> list[dict]:
    found = s.scalars(select(Audit).order_by(Audit.id.desc()).limit(limit))
    return [{"at": a.at, "who": a.who, "action": a.action, "target": a.target} for a in found]
