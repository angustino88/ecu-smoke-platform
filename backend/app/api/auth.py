from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import Db, Viewer
from app.core.config import get_settings
from app.models import User
from app.services import auth

router = APIRouter(prefix="/auth", tags=["login"])


class Login(BaseModel):
    id_token: str = Field(max_length=16_384)
    nonce_secret: str = Field(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class DevLogin(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    role: Literal["viewer", "tester", "admin"] = "admin"


def _user(user: User) -> dict:
    return {"id": user.id, "name": user.name, "username": user.username, "role": user.role}


@router.get("/config")
def config() -> dict:
    """What the start page needs. None of this is secret."""
    s = get_settings()
    return {
        "authority": f"{s.aad_authority}/{s.aad_tenant_id}",
        "client_id": s.aad_client_id,
        "dev_login": s.dev_login,
    }


@router.get("/me")
def me(user: Viewer) -> dict:
    return _user(user)


@router.post("/login")
def login(body: Login, response: Response, s: Db) -> dict:
    try:
        user, token = auth.login(s, body.id_token, body.nonce_secret)
    except auth.LoginRefused as exc:
        raise HTTPException(401, str(exc)) from exc
    except auth.LoginUnavailable as exc:
        raise HTTPException(503, "The server cannot reach Microsoft to check the login.") from exc
    return _answer(response, user, token)


@router.post("/dev")
def dev_login(body: DevLogin, response: Response, s: Db) -> dict:
    try:
        user, token = auth.dev_login(s, body.name.strip(), body.role)
    except auth.LoginRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    return _answer(response, user, token)


def _answer(response: Response, user: User, token: str) -> dict:
    settings = get_settings()
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        path="/api",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return _user(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, s: Db) -> None:
    auth.logout(s, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/api")
