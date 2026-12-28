"""Login with Microsoft Entra ID, in the same way as in meas-viewer.

The browser signs in at Microsoft (authorization code and PKCE) and sends the ID token here. It is
checked, accepted once, and exchanged for a session cookie. Microsoft tokens are not stored.
"""

import base64
import hashlib
import logging
import secrets
import ssl
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from uuid import UUID

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import LoginNonce, User, UserSession, utcnow

log = logging.getLogger(__name__)

COOKIE = "smoke_session"
MAX_TOKEN_AGE = timedelta(minutes=10)
CLOCK_SKEW = timedelta(minutes=2)


class LoginRefused(Exception):
    """The message is shown to the person."""


class LoginUnavailable(Exception):
    pass


@lru_cache(maxsize=4)
def _keys(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, timeout=5, lifespan=3600, ssl_context=ssl.create_default_context())


def nonce_for(secret: str) -> str:
    """What the browser sends to Microsoft. Only the browser knows the secret itself."""
    digest = hashlib.sha256(secret.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _verify(id_token: str, nonce_secret: str) -> dict:
    s = get_settings()
    base = f"{s.aad_authority}/{s.aad_tenant_id}"
    try:
        key = _keys(f"{base}/discovery/v2.0/keys").get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            key.key,
            algorithms=["RS256"],
            audience=s.aad_client_id,
            issuer=f"{base}/v2.0",
            leeway=CLOCK_SKEW,
            options={"require": ["exp", "iat", "iss", "aud", "tid", "oid", "nonce"]},
        )
        if UUID(claims["tid"]) != UUID(s.aad_tenant_id):
            raise ValueError("wrong tenant")
        if not secrets.compare_digest(claims["nonce"], nonce_for(nonce_secret)):
            raise ValueError("wrong nonce")
        if datetime.now(UTC) - datetime.fromtimestamp(claims["iat"], UTC) > (
            MAX_TOKEN_AGE + CLOCK_SKEW
        ):
            raise ValueError("token too old")
        return claims
    except jwt.PyJWKClientConnectionError as exc:
        log.error("The Microsoft signing keys cannot be loaded: %s", exc)
        raise LoginUnavailable from exc
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError) as exc:
        log.info("Login refused: %s", exc)
        raise LoginRefused(
            "The Microsoft login is not valid or has expired. Sign in again."
        ) from exc


def _check_account(claims: dict) -> str:
    username = str(claims.get("preferred_username") or "").strip()
    if "#ext#" in username.lower() or claims.get("acct") == 1:
        raise LoginRefused("Guest accounts cannot use this server.")
    allowed = {d.lower() for d in get_settings().aad_allowed_domains}
    if allowed and username.rpartition("@")[2].lower() not in allowed:
        raise LoginRefused("Your account is not allowed to use this server.")
    return username


def login(s: Session, id_token: str, nonce_secret: str) -> tuple[User, str]:
    """The user, and the session token for the cookie"""
    claims = _verify(id_token, nonce_secret)
    username = _check_account(claims)
    digest = hash_of(claims["nonce"])
    s.add(LoginNonce(digest=digest, expires_at=utcnow() + MAX_TOKEN_AGE + 2 * CLOCK_SKEW))
    try:
        s.flush()
    except IntegrityError as exc:
        s.rollback()
        raise LoginRefused("This login was already used. Sign in again.") from exc
    name = str(claims.get("name") or "").strip() or username or "Unknown"
    return _session(s, str(UUID(claims["tid"])), claims["oid"], username, name)


def dev_login(s: Session, name: str, role: str) -> tuple[User, str]:
    """Without Microsoft, only with DEV_LOGIN=true"""
    if not get_settings().dev_login:
        raise LoginRefused("This server only accepts the login with Microsoft.")
    user, token = _session(s, "dev", name.lower(), name, name)
    user.role = role
    s.commit()
    return user, token


def _session(s: Session, tenant: str, oid: str, username: str, name: str) -> tuple[User, str]:
    settings = get_settings()
    user = s.scalar(select(User).filter_by(tenant_id=tenant, object_id=oid))
    if user is None:
        user = User(tenant_id=tenant, object_id=oid, role=settings.default_role)
        s.add(user)
    elif not user.active:
        s.commit()  # the token stays used
        raise LoginRefused("Your account is disabled on this server.")
    user.username, user.name = username, name
    if username.lower() in {a.lower() for a in settings.admins}:
        user.role = "admin"
    user.last_login_at = utcnow()
    s.flush()
    token = secrets.token_urlsafe(32)
    until = utcnow() + timedelta(hours=settings.session_hours)
    s.add(UserSession(token_hash=hash_of(token), user_id=user.id, expires_at=until))
    s.commit()
    return user, token


def hash_of(token: str) -> str:
    """The database only holds hashes, so a copy of it has no usable token."""
    return hashlib.sha256(token.encode()).hexdigest()


def user_for(s: Session, token: str | None) -> User | None:
    session = s.get(UserSession, hash_of(token)) if token else None
    if session is None or session.expires_at < utcnow() or not session.user.active:
        return None
    return session.user


def logout(s: Session, token: str | None) -> None:
    if token and (session := s.get(UserSession, hash_of(token))):
        s.delete(session)
        s.commit()
