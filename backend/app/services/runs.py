"""The queue of runs. PostgreSQL decides who gets a run, so there can be several servers."""

import copy
import logging
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.files import problems
from ecu_smoke.spec.models import Pipeline
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Bench,
    Build,
    Document,
    Question,
    Run,
    RunEvent,
    RunTest,
    Schedule,
    User,
    utcnow,
)
from app.services import assets, documents, results
from app.services.audit import note
from app.services.auth import hash_of
from app.services.errors import Conflict, NotFound, ServiceError

log = logging.getLogger(__name__)
ONLINE = timedelta(seconds=60)


def folder(run_id: int) -> Path:
    return get_settings().data_dir / "runs" / str(run_id)


def find(s: Session, run_id: int) -> Run:
    run = s.get(Run, run_id)
    if not run:
        raise NotFound(f"There is no run {run_id}.")
    return run


def create(
    s: Session,
    user: User | None,
    *,
    project: str = "",
    kind: str = "pipeline",
    pipeline: Document | None = None,
    steps: list[Any] | None = None,
    test: dict[str, Any] | None = None,
    build: Build | None = None,
    bench: str | None = None,
    variables: dict[str, Any] | None = None,
    trigger: str = "person",
) -> Run:
    """Checks everything first, so that a mistake is not found by the bench at night."""
    snapshot = assets.current(s)
    benches = snapshot.content["benches"]
    if bench and bench not in benches:
        raise NotFound(f"There is no bench {bench}.")
    project = pipeline.project if pipeline else project
    if build and (build.project != project or not build.complete):
        raise ServiceError("This build is not complete, or it is of another project.")

    title, content, needs = f"Check of {bench}", None, set()
    if kind != "check":
        if pipeline:
            title, content = pipeline.name, pipeline.content
        elif test:
            title = f"Try {test.get('id')}"
            content = {"stages": [{"name": "Try", "steps": [_only(test)]}]}
        else:
            title = "Try steps"
            content = {"stages": [{"name": "Try", "steps": steps or []}]}
        if user:
            documents.check_rights(user, [content, test])
        values = {"sw_version": build.version} if build else {}
        # The files get their place on the bench PC later. Here it is enough that there is one.
        values |= {f.kind: f.name for f in build.files} if build else {}
        try:
            planner = documents.planner(s, snapshot, project, test, build=values)
            stages = planner.plan_pipeline(Pipeline.model_validate(content), variables)
        except ValidationError as error:
            raise ServiceError(problems(error)) from error
        except SpecError as error:
            raise ServiceError(str(error)) from error
        for stage in stages:
            if stage.status == "invalid":
                raise ServiceError(f"{stage.stage.name}: {stage.reason}")
            needs |= stage.needs
        fitting = [b for b, v in benches.items() if needs <= set(v["capabilities"])]
        if bench and bench not in fitting:
            missing = needs - set(benches[bench]["capabilities"])
            raise ServiceError(f"Bench {bench} has no {', '.join(sorted(missing))}.")
        if not fitting:
            raise ServiceError(f"No bench has all of this: {', '.join(sorted(needs))}.")
    elif not bench:
        raise ServiceError("Choose a bench.")

    if pipeline and trigger != "person":  # an older build that still waits is no longer of interest
        old = select(Run).filter_by(pipeline_id=pipeline.id, state="queued", trigger=trigger)
        for run in s.scalars(old.with_for_update(skip_locked=True)):
            _finish(run, "canceled", "A newer run has replaced this one.")

    run = Run(
        kind=kind,
        project=project,
        title=title,
        pipeline_id=pipeline.id if pipeline else None,
        pipeline_version=pipeline.version if pipeline else None,
        build_id=build.id if build else None,
        build_version=build.version if build else "",
        snapshot_id=snapshot.id,
        trigger=trigger,
        created_by=user.name if user else "Schedule",
        owner_id=user.id if user else None,
        bench_wanted=bench,
        needs=sorted(needs),
        payload={
            "kind": "check" if kind == "check" else "pipeline",
            "project": project or next(iter(snapshot.content["projects"]), ""),
            "snapshot": snapshot.id,
            "data": documents.web_data(s, project) if project else None,
            "tests": documents.web_tests(s, project, test) if project else None,
            "pipeline": content,
            "variables": variables or {},
            "build": {
                "id": build.id,
                "values": {"sw_version": build.version},
                "files": [
                    {"id": f.id, "name": f.name, "kind": f.kind, "sha256": f.sha256}
                    for f in build.files
                ],
            }
            if build
            else None,
        },
    )
    s.add(run)
    s.flush()
    note(s, user or "Schedule", "started run", f"{run.id} {title}")
    return run


def _only(test: dict[str, Any]) -> dict[str, Any]:
    return {"suite.run": {"level": "full", "only": [test.get("id")]}}


def again(s: Session, user: User, old: Run, only_failed: bool = False) -> Run:
    """With the same steps, tests, data and build as before, also if they have changed since then"""
    documents.check_rights(user, old.payload.get("pipeline"))
    copied = ("kind", "project", "title", "pipeline_id", "pipeline_version", "build_id")
    copied += ("build_version", "snapshot_id", "bench_wanted", "needs", "payload")
    if (old.payload.get("build") or {}).get("id") != old.build_id:
        raise ServiceError("The build of this run was deleted.")
    run = Run(
        **{name: getattr(old, name) for name in copied},
        created_by=user.name,
        owner_id=user.id,
    )
    if only_failed:
        _leave_out_passed(s, old, run)
    s.add(run)
    s.flush()
    note(s, user, "started run", f"{run.id} {run.title}, again after {old.id}")
    return run


def _leave_out_passed(s: Session, old: Run, run: Run) -> None:
    """Flashing and the other steps stay. It is not a run of the pipeline for statistics, because
    a run with only the failed tests says nothing about the software as a whole."""
    failed = select(RunTest.test).where(RunTest.run_id == old.id, RunTest.verdict.in_(results.BAD))
    chosen = sorted(set(s.scalars(failed)))
    if not chosen:
        raise ServiceError("No test of this run has failed.")
    pipeline = copy.deepcopy(old.payload["pipeline"])
    for stage in pipeline["stages"]:
        for step in stage["steps"]:
            if isinstance(step, dict) and "suite.run" in step:
                given = step["suite.run"]
                level = given if isinstance(given, str) else (given or {}).get("level", "smoke")
                step["suite.run"] = {"level": level, "only": chosen}
    run.payload = old.payload | {"pipeline": pipeline}
    run.kind, run.title = "try", f"{old.title}: failed tests of run {old.id}"


def usual(s: Session, run: Run) -> float | None:
    """Seconds that this pipeline normally needs, so that a page can say how far a run is"""
    if not run.pipeline_id:
        return None
    query = select(Run.started_at, Run.finished_at).where(
        Run.pipeline_id == run.pipeline_id,
        Run.kind == "pipeline",
        Run.state == "finished",
        Run.verdict.in_(("passed", "failed")),
        Run.started_at.is_not(None),
        Run.id != run.id,
    )
    times = [
        (end - start).total_seconds()
        for start, end in s.execute(query.order_by(Run.id.desc()).limit(5))
    ]
    return sum(times) / len(times) if times else None


def activity(s: Session, since: datetime) -> dict[str, Any]:
    """What each bench has done since then, oldest first, and what still waits"""
    query = select(Run).where(
        Run.bench.is_not(None),
        Run.started_at.is_not(None),
        (Run.finished_at >= since) | (Run.state == "running"),
    )
    benches: dict[str, list[dict[str, Any]]] = {}
    for run in reversed(list(s.scalars(query.order_by(Run.id.desc()).limit(2000)))):
        names = ("id", "title", "kind", "project", "state", "verdict", "started_at", "finished_at")
        entry = {name: getattr(run, name) for name in names} | {"build": run.build_version}
        benches.setdefault(run.bench, []).append(entry)
    waiting = s.scalars(select(Run).filter_by(state="queued").order_by(Run.id).limit(50))
    names = ("id", "title", "project", "bench_wanted", "created_by", "created_at")
    return {
        "benches": benches,
        "waiting": [{name: getattr(run, name) for name in names} for run in waiting],
    }


# ---- For the agent


def lease(s: Session, bench_name: str, info: dict[str, Any]) -> tuple[Run, str] | None:
    """The next run for this bench and its token"""
    bench = s.get(Bench, bench_name, with_for_update=True)
    now = utcnow()
    bench.last_seen, bench.info = now, info
    # An agent that asks for work has none. It has lost this one, for example with its disk.
    for lost in s.scalars(select(Run).filter_by(bench=bench_name, state="running")):
        if _back_to_queue(lost):
            s.flush()
            continue
        _give_up(s, lost, bench, "The agent has started again without the result of this run.")

    caps = assets.current(s).content["benches"].get(bench_name, {}).get("capabilities", [])
    query = (
        select(Run)
        .where(Run.state == "queued")
        .where(
            (Run.bench_wanted == bench_name)
            | (Run.bench_wanted.is_(None) & Run.needs.contained_by(caps))
        )
        .order_by(Run.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if bench.blocked:
        query = query.where(Run.kind == "check")
    if bench.booked_until and bench.booked_until > now:
        query = query.where(Run.owner_id == bench.booked_by)
    run = s.scalar(query)
    if not run:
        return None
    token = secrets.token_urlsafe(32)
    run.state, run.bench, run.token_hash = "running", bench_name, hash_of(token)
    run.started_at = run.last_contact = now
    return run, token


def add_events(s: Session, run: Run, events: list[dict[str, Any]]) -> None:
    """Events can come twice after a network problem. Their number tells."""
    now = utcnow()
    run.last_contact = now
    bench = s.get(Bench, run.bench)
    bench.last_seen = now
    for event in sorted(events, key=lambda e: e["number"]):
        if event["number"] != run.last_event + 1:
            continue
        run.last_event = event["number"]
        s.add(RunEvent(run_id=run.id, **event))
        data = event["data"]
        if event["kind"] == "question":
            until = now + timedelta(seconds=float(data["timeout"]))
            s.add(
                Question(run_id=run.id, name=data["question"], message=data["message"], until=until)
            )
            s.flush()
        elif event["kind"] == "question_closed":
            if question := s.get(Question, (run.id, data["question"])):
                question.closed = True


def answers(s: Session, run: Run) -> dict[str, Any]:
    found = s.scalars(select(Question).filter_by(run_id=run.id).where(Question.yes.is_not(None)))
    return {q.name: {"yes": q.yes, "who": q.who} for q in found}


def finish(s: Session, run: Run, outcome: dict[str, Any]) -> None:
    if run.state == "finished" and not run.lost:
        return  # sent twice
    late = run.lost
    _finish(run, outcome["verdict"], outcome.get("reason", ""))
    run.counts = outcome.get("counts", {})
    run.release = outcome.get("release")
    if run.canceled_by and run.verdict == "canceled":
        run.reason = f"{run.canceled_by} has canceled the run."
    results.store(s, run, outcome.get("tests", []))
    s.query(Question).filter_by(run_id=run.id).update({"closed": True})
    bench = s.get(Bench, run.bench)
    bench.last_seen = utcnow()
    if outcome.get("devices"):
        bench.devices = outcome["devices"]
        bench.checked_at = utcnow()
    if outcome.get("unsafe") and not bench.blocked:
        bench.blocked = f"Run {run.id} did not end normally. Check the ECU and the devices."
    if late:
        log.info("Run %s was given up, but its result has come late", run.id)


def _back_to_queue(run: Run) -> bool:
    """The answer with this run never reached the agent, so nothing has started."""
    if run.last_contact != run.started_at or run.canceled_by:
        return False
    run.state, run.bench, run.token_hash = "queued", None, None
    run.started_at = run.last_contact = None
    return True


def _finish(run: Run, verdict: str, reason: str) -> None:
    run.state, run.lost = "finished", False
    run.verdict, run.reason, run.finished_at = verdict, reason, utcnow()


def _give_up(s: Session, run: Run, bench: Bench, reason: str) -> None:
    """The ECU may be half flashed, so nothing starts again by itself."""
    _finish(run, "error", reason)
    run.lost = True
    if not bench.blocked:
        bench.blocked = f"Contact lost during run {run.id}. Check the ECU and the devices."
    s.query(Question).filter_by(run_id=run.id).update({"closed": True})
    s.flush()


def cancel(s: Session, user: User, run: Run) -> None:
    if run.state == "finished":
        raise Conflict("This run has already ended.")
    run.canceled_by = user.name
    if run.state == "queued":
        _finish(run, "canceled", f"{user.name} has canceled the run.")
    note(s, user, "canceled run", str(run.id))


def answer(s: Session, user: User, run: Run, name: str, yes: bool) -> None:
    question = s.get(Question, (run.id, name), with_for_update=True)
    if not question or question.closed or question.yes is not None:
        raise Conflict("This question is already answered, or it is too late.")
    question.yes, question.who = yes, user.name
    note(s, user, "answered", f"run {run.id}: {question.message} {'Yes' if yes else 'No'}")


def give_up_lost(s: Session) -> int:
    limit = utcnow() - timedelta(minutes=get_settings().lost_after_minutes)
    query = select(Run).where(Run.state == "running", Run.last_contact < limit)
    lost = list(s.scalars(query.with_for_update(skip_locked=True)))
    for run in lost:
        if _back_to_queue(run):
            continue
        minutes = get_settings().lost_after_minutes
        reason = f"No contact with the bench for {minutes} minutes."
        _give_up(s, run, s.get(Bench, run.bench), reason)
    return len(lost)


# ---- Schedules


def start_scheduled(s: Session, schedule: Schedule, build: Build | None) -> None:
    pipeline = s.get(Document, schedule.pipeline_id)
    if not pipeline or pipeline.deleted:
        schedule.enabled = False
        return
    if build is None:
        newest = select(func.max(Build.id)).filter_by(project=pipeline.project, complete=True)
        build_id = s.scalar(newest)
        build = s.get(Build, build_id) if build_id else None
    trigger = "build" if schedule.kind == "build" else "time"
    try:
        with s.begin_nested():
            create(
                s,
                None,
                pipeline=pipeline,
                build=build,
                bench=schedule.bench,
                variables=schedule.variables,
                trigger=trigger,
            )
        schedule.problem = ""
    except ServiceError as error:
        schedule.problem = str(error)
        log.warning("Schedule %s could not start: %s", schedule.id, error)


def start_due(s: Session) -> int:
    """If the server was off at the time, the run starts once when it is back."""
    from app.services.schedules import next_time

    now = utcnow()
    query = select(Schedule).where(
        Schedule.enabled, Schedule.kind == "time", Schedule.next_at <= now
    )
    due = list(s.scalars(query.with_for_update(skip_locked=True)))
    for schedule in due:
        schedule.next_at = next_time(schedule.cron, schedule.timezone, now)
        start_scheduled(s, schedule, None)
    return len(due)


def on_build(s: Session, build: Build) -> None:
    query = (
        select(Schedule)
        .join(Document, Document.id == Schedule.pipeline_id)
        .where(Schedule.enabled, Schedule.kind == "build", Document.project == build.project)
    )
    for schedule in s.scalars(query):
        start_scheduled(s, schedule, build)


def tidy(s: Session) -> int:
    """Files and events of old runs. The result and the history stay."""
    import shutil

    limit = utcnow() - timedelta(days=get_settings().keep_days)
    old = select(Run.id).where(Run.finished_at < limit, Run.last_event > 0).limit(200)
    ids = list(s.scalars(old))
    for run_id in ids:
        shutil.rmtree(folder(run_id), ignore_errors=True)
    s.query(RunEvent).where(RunEvent.run_id.in_(ids)).delete()
    s.execute(update(Run).where(Run.id.in_(ids)).values(last_event=0, files={}))
    return len(ids)
