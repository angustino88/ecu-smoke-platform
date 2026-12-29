"""Background jobs.

A message only has the name of the job and an ID. PostgreSQL knows the rest, so a lost message does
no harm: `tick` finds what was not done.
"""

import logging
import threading
from datetime import timedelta

from celery import Celery, signals
from sqlalchemy import delete, select

from app.core import observe
from app.core.config import get_settings
from app.core.db import session_scope
from app.models import Build, LoginNonce, Snapshot, UserSession, utcnow
from app.services import assets, builds, runs

log = logging.getLogger(__name__)

celery = Celery("smoke", broker=get_settings().redis_url)
celery.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={"tick": {"task": "tick", "schedule": 20.0, "options": {"expires": 15}}},
)


@signals.setup_logging.connect
def _logs(**_) -> None:
    """The same logs as the server"""
    observe.set_up_logs(get_settings().log_json)


@celery.task(name="index_build")
def index_build(build_id: int) -> None:
    with session_scope() as s:
        builds.index(s, build_id)


@celery.task(name="tick")
def tick() -> None:
    """Every 20 seconds"""
    for part in (_first_assets, runs.start_due, runs.give_up_lost, runs.tidy, _forget_logins):
        try:
            with session_scope() as s:
                part(s)
        except Exception:
            log.exception("%s has failed", part.__name__)
    with session_scope() as s:
        old = utcnow() - timedelta(minutes=2)
        waiting = select(Build.id).where(
            Build.complete, Build.variables.is_(None), Build.created_at < old
        )
        ids = list(s.scalars(waiting))
    for build_id in ids:
        index_build(build_id)


def _first_assets(s) -> None:
    """A new server loads the tests by itself. Later, an administrator decides when."""
    if get_settings().assets_repository and not s.scalar(select(Snapshot.id).limit(1)):
        assets.sync(s)


def _forget_logins(s) -> None:
    s.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    s.execute(delete(LoginNonce).where(LoginNonce.expires_at < utcnow()))


def send(task, *arguments) -> None:
    """After the commit"""
    if get_settings().job_backend == "celery":
        try:
            task.delay(*arguments)
        except Exception:
            log.exception("%s could not be sent. The next tick does it", task.name)
    else:
        threading.Thread(target=task, args=arguments, daemon=True).start()
