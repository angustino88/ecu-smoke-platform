"""Tests, pipelines and project data that people edit. Every version is kept."""

from typing import Any

from ecu_smoke.errors import SmokeError, SpecError
from ecu_smoke.spec.files import OVERLAY, problems
from ecu_smoke.spec.models import Pipeline, TestCase
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, Revision, Snapshot, User, utcnow
from app.services import assets
from app.services.audit import note
from app.services.errors import Conflict, Forbidden, NotFound, ServiceError

DATA = "data"  # name of the only document of this kind in a project


def find(s: Session, kind: str, project: str, name: str) -> Document | None:
    found = s.scalar(select(Document).filter_by(kind=kind, project=project, name=name))
    return found if found and not found.deleted else None


def get(s: Session, kind: str, id: int) -> Document:
    document = s.get(Document, id)
    if not document or document.kind != kind or document.deleted:
        raise NotFound(f"This {kind} does not exist.")
    return document


def all_of(s: Session, kind: str, project: str | None = None) -> list[Document]:
    query = select(Document).filter_by(kind=kind, deleted=False).order_by(Document.name)
    return list(s.scalars(query.filter_by(project=project) if project else query))


def save(
    s: Session,
    user: User,
    kind: str,
    project: str,
    name: str,
    content: dict[str, Any],
    version: int | None,
) -> Document:
    """`version`: the one that the person has edited. Another one means that somebody was faster."""
    document = s.scalar(
        select(Document).filter_by(kind=kind, project=project, name=name).with_for_update()
    )
    there = document.version if document and not document.deleted else None
    if there != version:
        raise Conflict(
            f"{name} is already used."
            if version is None
            else "Somebody else has changed this in the meantime. Load the page again."
        )
    if document is None:
        document = Document(kind=kind, project=project, name=name, version=0)
        s.add(document)
    document.version = (document.version or 0) + 1
    document.content, document.deleted = content, False
    document.changed_by, document.changed_at = user.name, utcnow()
    s.flush()
    s.add(
        Revision(
            document_id=document.id,
            version=document.version,
            content=content,
            changed_by=user.name,
        )
    )
    note(s, user, f"saved {kind}", f"{project}/{name} version {document.version}")
    return document


def remove(s: Session, user: User, document: Document) -> None:
    """The versions stay, because old runs name them."""
    document.deleted = True
    note(s, user, f"deleted {document.kind}", f"{document.project}/{document.name}")


# ---- What a project consists of


def web_data(s: Session, project: str) -> dict[str, Any] | None:
    document = find(s, "data", project, DATA)
    return document.content if document else None


def web_tests(s: Session, project: str, instead: dict[str, Any] | None = None) -> dict[str, Any]:
    """`instead`: a test that is not saved yet"""
    tests = {d.name: d.content for d in all_of(s, "test", project)}
    if instead:
        tests[str(instead.get("id"))] = instead
    return {"tests": list(tests.values())}


def planner(
    s: Session,
    snapshot: Snapshot,
    project: str,
    test: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    build: dict[str, Any] | None = None,
):
    try:
        return assets.planner(
            snapshot,
            project,
            web_data(s, project) if data is None else data,
            web_tests(s, project, test),
            build,
        )
    except SmokeError as error:
        raise ServiceError(str(error).replace(f"{assets.folder()}/{snapshot.id}/", "")) from error
    except ValidationError as error:
        raise ServiceError(problems(error)) from error


# ---- Checks before saving


def _step_names(steps: Any) -> set[str]:
    """Names of all steps, also of those inside of others"""
    if isinstance(steps, dict):
        return set(steps).union(*(_step_names(v) for v in steps.values()))
    if isinstance(steps, list):
        return set().union(*(_step_names(v) for v in steps))
    return {steps} if isinstance(steps, str) else set()


def check_rights(user: User, content: Any) -> None:
    """`remote.run` can start anything on the other computer. Reviewed files in Git can use it."""
    if user.role != "admin" and "remote.run" in _step_names(content):
        raise Forbidden("Only administrators can use the step remote.run on the web page.")


def check_test(s: Session, user: User, project: str, content: dict[str, Any]) -> list[Any]:
    """The planned results of the test"""
    check_rights(user, content)
    try:
        test = TestCase.model_validate(content)
    except ValidationError as error:
        raise ServiceError(problems(error)) from error
    planned = planner(s, assets.current(s), project, content).plan(only=[test.id])
    wrong = [p for p in planned if p.status == "invalid"]
    if wrong:
        raise ServiceError(wrong[0].reason)
    return planned


def check_pipeline(s: Session, user: User, project: str, content: dict[str, Any]) -> list[Any]:
    check_rights(user, content)
    try:
        pipeline = Pipeline.model_validate(content)
        planned = planner(s, assets.current(s), project).plan_pipeline(pipeline)
    except ValidationError as error:
        raise ServiceError(problems(error)) from error
    except SpecError as error:
        raise ServiceError(str(error)) from error
    for stage in planned:
        if stage.status == "invalid":
            raise ServiceError(f"{stage.stage.name}: {stage.reason}")
    return planned


def check_data(s: Session, user: User, project: str, content: dict[str, Any]) -> list[Any]:
    check_rights(user, content)
    if wrong := set(content) - OVERLAY:
        raise ServiceError(f"{', '.join(sorted(wrong))} can only be changed in the file.")
    return planner(s, assets.current(s), project, data=content).plan()
