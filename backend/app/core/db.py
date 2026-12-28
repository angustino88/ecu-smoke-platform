from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=30)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit on success, roll back on error."""
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
        session.commit()


def get_session() -> Iterator[Session]:
    """FastAPI dependency. Endpoints commit explicitly."""
    with sessionmaker(get_engine(), expire_on_commit=False)() as session:
        yield session
