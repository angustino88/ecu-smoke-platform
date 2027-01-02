from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[str]: JSONB,
        str: Text,
    }


# ---- People


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "object_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str]
    object_id: Mapped[str]
    username: Mapped[str] = mapped_column(default="")
    name: Mapped[str] = mapped_column(default="")
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_login_at: Mapped[datetime] = mapped_column(default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship(lazy="joined")


class LoginNonce(Base):
    __tablename__ = "login_nonces"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime]


class Audit(Base):
    """Who has changed or started what"""

    __tablename__ = "audit"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    who: Mapped[str]
    action: Mapped[str]
    target: Mapped[str]


# ---- What is tested


class Snapshot(Base):
    """One commit of the assets repository"""

    __tablename__ = "snapshots"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    synced_at: Mapped[datetime] = mapped_column(default=utcnow)
    message: Mapped[str] = mapped_column(default="")
    content: Mapped[dict[str, Any]]  # projects, benches, test sets


class Document(Base):
    """What people edit on the web page: a test, a pipeline, or the data of a project"""

    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("kind", "project", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    project: Mapped[str]
    name: Mapped[str]
    version: Mapped[int]
    content: Mapped[dict[str, Any]]
    deleted: Mapped[bool] = mapped_column(default=False)
    changed_by: Mapped[str]
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)


class Revision(Base):
    """Every version that a document ever had"""

    __tablename__ = "revisions"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[dict[str, Any]]
    changed_by: Mapped[str]
    changed_at: Mapped[datetime] = mapped_column(default=utcnow)


class Build(Base):
    """A software build package"""

    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(primary_key=True)
    project: Mapped[str] = mapped_column(index=True)
    version: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    complete: Mapped[bool] = mapped_column(default=False)
    variables: Mapped[int | None]  # in the ELF file. Empty: not counted yet
    created_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    files: Mapped[list[BuildFile]] = relationship(
        order_by="BuildFile.id", cascade="all, delete-orphan", lazy="selectin"
    )


class BuildFile(Base):
    __tablename__ = "build_files"
    __table_args__ = (UniqueConstraint("build_id", "kind"), UniqueConstraint("build_id", "name"))

    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"))
    name: Mapped[str]
    kind: Mapped[str]  # how a flash profile calls it: $elf
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))


# ---- Runs


class Schedule(Base):
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    pipeline_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))  # time, build
    cron: Mapped[str] = mapped_column(default="")
    timezone: Mapped[str] = mapped_column(default="UTC")
    bench: Mapped[str | None]
    variables: Mapped[dict[str, Any]] = mapped_column(default=dict)
    enabled: Mapped[bool] = mapped_column(default=True)
    next_at: Mapped[datetime | None] = mapped_column(index=True)
    problem: Mapped[str] = mapped_column(default="")  # why the last start did not work
    created_by: Mapped[str]


class Bench(Base):
    __tablename__ = "benches"

    name: Mapped[str] = mapped_column(primary_key=True)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    register_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    register_until: Mapped[datetime | None]
    last_seen: Mapped[datetime | None]
    info: Mapped[dict[str, Any]] = mapped_column(default=dict)
    devices: Mapped[dict[str, Any]] = mapped_column(default=dict)
    checked_at: Mapped[datetime | None]
    blocked: Mapped[str] = mapped_column(default="")  # why nothing runs there
    booked_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    booked_until: Mapped[datetime | None]


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        # One bench runs one job at a time, whatever happens in the code
        Index("one_run_per_bench", "bench", unique=True, postgresql_where="state = 'running'"),
        Index("runs_by_state", "state", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # pipeline, try, check
    project: Mapped[str] = mapped_column(index=True)
    title: Mapped[str]
    pipeline_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    pipeline_version: Mapped[int | None]
    build_id: Mapped[int | None] = mapped_column(ForeignKey("builds.id", ondelete="SET NULL"))
    build_version: Mapped[str] = mapped_column(default="")
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id"))
    payload: Mapped[dict[str, Any]] = mapped_column(deferred=True)  # all that decides the result
    trigger: Mapped[str] = mapped_column(String(10), default="person")  # person, time, build
    created_by: Mapped[str]
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    bench_wanted: Mapped[str | None]
    needs: Mapped[list[str]] = mapped_column(default=list)
    state: Mapped[str] = mapped_column(String(10), default="queued")  # queued, running, finished
    bench: Mapped[str | None]
    token_hash: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None]
    last_contact: Mapped[datetime | None]
    last_event: Mapped[int] = mapped_column(default=0)
    canceled_by: Mapped[str | None]

    finished_at: Mapped[datetime | None]
    lost: Mapped[bool] = mapped_column(default=False)  # given up, but a late result still counts
    verdict: Mapped[str | None] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(default="")
    counts: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # What the release criteria of the project say. Only if it has some
    release: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), deferred=True)
    files: Mapped[dict[str, Any]] = mapped_column(default=dict)  # name and size


class RunEvent(Base):
    __tablename__ = "run_events"

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime]
    data: Mapped[dict[str, Any]]


class RunTest(Base):
    """Result of one test in one run, for the history"""

    __tablename__ = "run_tests"
    __table_args__ = (Index("run_tests_history", "test", "row"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    test: Mapped[str]
    row: Mapped[str]
    component: Mapped[str]
    title: Mapped[str]
    verdict: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str]
    signature: Mapped[str] = mapped_column(default="", server_default="")  # reason without numbers
    duration: Mapped[float]
    cause: Mapped[str | None] = mapped_column(String(10))  # of the newest review
    layer: Mapped[str] = mapped_column(default="", server_default="")  # that has the test
    owner: Mapped[str] = mapped_column(default="", server_default="")  # who looks first
    measurements: Mapped[list[Measurement]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Measurement(Base):
    """A measured value of one test in one run, for trends over many runs"""

    __tablename__ = "measurements"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_test_id: Mapped[int] = mapped_column(
        ForeignKey("run_tests.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    unit: Mapped[str]
    value: Mapped[float]
    low: Mapped[float | None]
    high: Mapped[float | None]
    verdict: Mapped[str] = mapped_column(String(10))


class Review(Base):
    """What a person has found out about a failed test. Never changed, only added."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_test_id: Mapped[int] = mapped_column(
        ForeignKey("run_tests.id", ondelete="CASCADE"), index=True
    )
    cause: Mapped[str] = mapped_column(String(10))  # software, test, bench, none
    comment: Mapped[str]
    ticket: Mapped[str]
    who: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=utcnow)


class Question(Base):
    __tablename__ = "questions"

    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    message: Mapped[str]
    until: Mapped[datetime]
    closed: Mapped[bool] = mapped_column(default=False)
    yes: Mapped[bool | None]
    who: Mapped[str | None]
