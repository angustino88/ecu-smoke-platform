"""Results of many runs: what has changed, what fails often, how values move, what was reviewed"""

import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from ecu_smoke.engine.plan import PlannedTest as Planned
from ecu_smoke.errors import SmokeError
from ecu_smoke.spec import trace
from ecu_smoke.spec.links import link
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Measurement, Review, Run, RunTest, User, utcnow
from app.services import assets, documents
from app.services.audit import note
from app.services.errors import NotFound, ServiceError

BAD = ("failed", "error")
COUNTED = ("passed", *BAD)  # tests that really ran


def key_of(test: str, row: str) -> str:
    return f"{test}[{row}]" if row else test


def signature(reason: str) -> str:
    """The reason without its numbers, so that the same problem looks the same in every run"""
    text = re.sub(r"0x[0-9A-Fa-f]+|\b[0-9A-F]{2}(?: [0-9A-F]{2})+\b|\d+(?:\.\d+)?", "#", reason)
    return text[:300]


WORST = ("failed", "error", "canceled", "passed", "not run", "not set up", "skipped")


def store(s: Session, run: Run, tests: list[dict[str, Any]]) -> None:
    """The result of each test and its measured values. A test that has run in two stages has one
    result, the worse one: else a failure in the smoke stage would hide behind a later success."""
    s.query(RunTest).filter_by(run_id=run.id).delete()  # the measurements go with them
    worst: dict[str, dict[str, Any]] = {}
    for data in tests:
        old = worst.setdefault(key_of(data["id"], data["row"]), data)
        if WORST.index(data["verdict"]) < WORST.index(old["verdict"]):
            worst[key_of(data["id"], data["row"])] = data
    for data in worst.values():
        test = RunTest(
            run_id=run.id,
            test=data["id"],
            **{k: data[k] for k in ("row", "component", "title", "verdict", "reason")},
            duration=data["duration"],
            layer=data.get("layer", ""),  # an older bench PC does not send these two
            owner=data.get("owner", ""),
            signature=signature(data["reason"]) if data["verdict"] in BAD else "",
        )
        s.add(test)
        found: dict[str, dict] = {}
        for step in data.get("steps", []):
            for m in step.get("measurements", []):
                # The same value measured twice: the failed one counts, else the last one
                if found.get(m["name"], {}).get("verdict") != "failed":
                    found[m["name"]] = m
        test.measurements = [
            Measurement(**{k: m[k] for k in ("name", "unit", "value", "low", "high", "verdict")})
            for m in found.values()
        ]


# ---- One run


def before(s: Session, run: Run) -> Run | None:
    """The run of the same pipeline before this one, to see what is new"""
    if not run.pipeline_id:
        return None
    query = select(Run).where(
        Run.pipeline_id == run.pipeline_id,
        Run.kind == "pipeline",
        Run.id < run.id,
        Run.state == "finished",
        select(RunTest.id).where(RunTest.run_id == Run.id).exists(),
    )
    return s.scalar(query.order_by(Run.id.desc()).limit(1))


def _tests(s: Session, run_id: int) -> dict[str, RunTest]:
    found = s.scalars(select(RunTest).filter_by(run_id=run_id).order_by(RunTest.id))
    return {key_of(t.test, t.row): t for t in found}


def change(old: str | None, new: str) -> str:
    if new in BAD:
        return "still failing" if old in BAD else "new failure" if old else ""
    return "fixed" if new == "passed" and old in BAD else ""


def of_run(s: Session, run: Run, against: Run | None) -> dict[str, Any]:
    now = _tests(s, run.id)
    then = _tests(s, against.id) if against else {}
    reviews = defaultdict(list)
    ids = [t.id for t in now.values()]
    for r in s.scalars(select(Review).where(Review.run_test_id.in_(ids)).order_by(Review.id)):
        reviews[r.run_test_id].append(_review(r))
    open_ones = [t for t in now.values() if t.verdict in BAD and not t.cause]
    known = _known(s, run, open_ones)
    return {
        "against": {"id": against.id, "build": against.build_version} if against else None,
        "tests": [
            {
                "id": t.id,
                "key": key,
                "test": t.test,
                "row": t.row,
                "component": t.component,
                "title": t.title,
                "verdict": t.verdict,
                "reason": t.reason,
                "duration": t.duration,
                "layer": t.layer,
                "owner": t.owner,
                "before": then[key].verdict if key in then else None,
                "duration_before": then[key].duration if key in then else None,
                "change": change(then[key].verdict if key in then else None, t.verdict),
                "cause": t.cause,
                "reviews": reviews[t.id],
                "known": known.get(t.id),
            }
            for key, t in now.items()
        ],
        "missing": [key for key in then if key not in now],
    }


def _review(review: Review) -> dict[str, Any]:
    names = ("cause", "comment", "ticket", "who", "at")
    return {name: getattr(review, name) for name in names}


def _known(s: Session, run: Run, tests: list[RunTest]) -> dict[int, dict[str, Any]]:
    """The last review of the same test with the same reason. A person only has to confirm it."""
    result: dict[int, dict[str, Any]] = {}
    for test in tests:
        query = (
            select(Review, RunTest.run_id)
            .join(RunTest, RunTest.id == Review.run_test_id)
            .join(Run, Run.id == RunTest.run_id)
            .where(
                RunTest.test == test.test,
                RunTest.row == test.row,
                RunTest.signature == test.signature,
                Run.project == run.project,
                RunTest.run_id != run.id,
            )
            .order_by(Review.id.desc())
            .limit(1)
        )
        if found := s.execute(query).first():
            result[test.id] = _review(found[0]) | {"run": found[1]}
    return result


def review(
    s: Session, user: User, run: Run, ids: list[int], cause: str, comment: str, ticket: str
) -> None:
    """Adds an opinion. The verdict of the test and older reviews stay as they are."""
    found = list(s.scalars(select(RunTest).where(RunTest.run_id == run.id, RunTest.id.in_(ids))))
    if len(found) != len(set(ids)):
        raise NotFound("One of these tests does not belong to the run.")
    if wrong := [t.test for t in found if t.verdict not in BAD]:
        raise ServiceError(f"{wrong[0]} has not failed, so there is nothing to review.")
    for test in found:
        test.cause = cause
        s.add(
            Review(run_test_id=test.id, cause=cause, comment=comment, ticket=ticket, who=user.name)
        )
    names = ", ".join(key_of(t.test, t.row) for t in found)
    note(s, user, f"reviewed as {cause}", f"run {run.id}: {names}"[:500])


def measurements(s: Session, run: Run, against: Run | None) -> list[dict[str, Any]]:
    def of(run_id: int) -> dict[tuple[str, str], Measurement]:
        query = select(Measurement, RunTest).join(RunTest).where(RunTest.run_id == run_id)
        rows = s.execute(query.order_by(Measurement.id))
        return {(key_of(t.test, t.row), m.name): m for m, t in rows}

    old = of(against.id) if against else {}
    return [
        {
            "test": place[0],
            "name": m.name,
            "unit": m.unit,
            "value": m.value,
            "low": m.low,
            "high": m.high,
            "verdict": m.verdict,
            "before": old[place].value if place in old else None,
        }
        for place, m in of(run.id).items()
    ]


# ---- Many runs


def _runs(project: str, since: datetime | None = None, until: datetime | None = None):
    query = select(Run).where(
        Run.project == project,
        Run.kind == "pipeline",
        Run.state == "finished",
        Run.verdict != "canceled",
        select(RunTest.id).where(RunTest.run_id == Run.id).exists(),
    )
    query = query.where(Run.finished_at >= since) if since else query
    query = query.where(Run.finished_at < until) if until else query
    return query.order_by(Run.id.desc())


def history(s: Session, project: str, test: str, most: int) -> list[dict[str, Any]]:
    """The last results of one test with its rows, newest first"""
    query = (
        select(RunTest, Run)
        .join(Run, Run.id == RunTest.run_id)
        .where(Run.project == project, RunTest.test == test, Run.kind == "pipeline")
        .order_by(RunTest.id.desc())
        .limit(most)
    )
    return [
        {
            "run": run.id,
            "at": run.finished_at,
            "build": run.build_version,
            "bench": run.bench,
            "row": t.row,
            "verdict": t.verdict,
            "reason": t.reason,
            "duration": t.duration,
            "cause": t.cause,
        }
        for t, run in s.execute(query)
    ]


def trends(s: Session, project: str, test: str, row: str, most: int) -> list[dict[str, Any]]:
    """Each measured value of a test over the last runs, oldest first"""
    ids = [r.id for r in s.scalars(_runs(project).limit(most))]
    query = (
        select(Measurement, Run)
        .join(RunTest, RunTest.id == Measurement.run_test_id)
        .join(Run, Run.id == RunTest.run_id)
        .where(RunTest.test == test, RunTest.row == row, Run.id.in_(ids))
        .order_by(Run.id, Measurement.id)
    )
    result: dict[str, dict[str, Any]] = {}
    for m, run in s.execute(query):
        entry = result.setdefault(m.name, {"name": m.name, "unit": m.unit, "points": []})
        entry["points"].append(
            {
                "run": run.id,
                "at": run.finished_at,
                "build": run.build_version,
                "bench": run.bench,
                "value": m.value,
                "low": m.low,
                "high": m.high,
                "verdict": m.verdict,
            }
        )
    return list(result.values())


def _rate(counts: Counter[str]) -> float | None:
    ran = sum(counts[v] for v in COUNTED)
    return counts["passed"] / ran if ran else None


def overview(s: Session, project: str, days: int) -> dict[str, Any]:
    now = utcnow()
    since = now - timedelta(days=days)
    found = list(s.scalars(_runs(project, since).limit(500)))
    earlier = list(s.scalars(_runs(project, since - timedelta(days=days), since).limit(500)))
    found.reverse()  # oldest first, as a curve shows it

    builds = {r.id: r.build_version for r in found}
    tests: dict[str, dict[str, Any]] = {}
    last: dict[tuple[str, str], str] = {}  # verdict by test and build
    parts: dict[str, dict[int, list[int]]] = {}  # how many passed and failed, by component and run
    query = select(RunTest).where(RunTest.run_id.in_(builds)).order_by(RunTest.run_id, RunTest.id)
    for t in s.scalars(query):
        if t.verdict not in COUNTED:
            continue
        part = parts.setdefault(t.component, {}).setdefault(t.run_id, [0, 0])
        part[t.verdict in BAD] += 1
        key = key_of(t.test, t.row)
        entry = tests.setdefault(
            key,
            {"key": key, "test": t.test, "runs": 0, "failures": 0, "changes": 0, "time": 0.0},
        )
        entry |= {"title": t.title, "verdict": t.verdict, "last_run": t.run_id}
        entry["runs"] += 1
        entry["failures"] += t.verdict in BAD
        entry["time"] += t.duration
        place = (key, builds[t.run_id])
        entry["changes"] += (last.get(place, t.verdict) in BAD) != (t.verdict in BAD)
        last[place] = t.verdict
    for entry in tests.values():
        entry["duration"] = entry.pop("time") / entry["runs"]

    def most(name: str) -> list[dict[str, Any]]:
        rows = [t for t in tests.values() if t[name]]
        return sorted(rows, key=lambda t: (-t[name], t["key"]))[:8]

    def total(some: list[Run]) -> Counter[str]:
        return sum((Counter(r.counts) for r in some), Counter())

    open_ones = select(func.count(RunTest.id)).where(
        RunTest.run_id.in_(builds), RunTest.verdict.in_(BAD), RunTest.cause.is_(None)
    )
    teams = (
        select(
            RunTest.owner,
            func.count(),
            func.count().filter(RunTest.cause.is_(None)),
            func.max(RunTest.run_id),
        )
        .where(RunTest.run_id.in_(builds), RunTest.verdict.in_(BAD))
        .group_by(RunTest.owner)
        .order_by(func.count().desc(), RunTest.owner)
    )
    causes = (
        select(RunTest.cause, func.count())
        .where(RunTest.run_id.in_(builds), RunTest.verdict.in_(BAD))
        .group_by(RunTest.cause)
    )
    times = [
        (r.finished_at - r.started_at).total_seconds() for r in found if r.started_at and r.bench
    ]
    return {
        "runs": [
            {
                "id": r.id,
                "title": r.title,
                "build": r.build_version,
                "bench": r.bench,
                "verdict": r.verdict,
                "counts": r.counts,
                "at": r.finished_at,
                "duration": (r.finished_at - r.started_at).total_seconds() if r.started_at else 0,
            }
            for r in found
        ],
        "pass_rate": _rate(total(found)),
        "pass_rate_before": _rate(total(earlier)),
        "runs_before": len(earlier),
        "duration": sum(times) / len(times) if times else None,
        "open": s.scalar(open_ones),
        "causes": {cause or "open": number for cause, number in s.execute(causes)},
        "teams": [
            {"name": owner, "failures": bad, "open": unclear, "last_run": last}
            for owner, bad, unclear, last in s.execute(teams)
        ],
        "failing": most("failures"),
        "unstable": most("changes"),
        "slow": most("duration"),
        "benches": _busy(s, since, now),
        "components": [{"name": name, "runs": parts[name]} for name in sorted(parts)],
    }


def _busy(s: Session, since: datetime, now: datetime) -> list[dict[str, Any]]:
    """Share of the time in which a bench has worked, for all projects"""
    seconds: Counter[str] = Counter()
    query = select(Run.bench, Run.started_at, Run.finished_at).where(
        Run.bench.is_not(None),
        Run.started_at.is_not(None),
        func.coalesce(Run.finished_at, now) >= since,
    )
    for bench, start, end in s.execute(query):
        seconds[bench] += max(((end or now) - max(start, since)).total_seconds(), 0)
    window = (now - since).total_seconds()
    return [{"name": n, "busy": min(v / window, 1)} for n, v in sorted(seconds.items())]


def coverage(s: Session, project: str) -> dict[str, Any]:
    """Which requirement is checked by which test, and with what result. With a file of
    requirements, also those without any test are here."""
    planner = documents.planner(s, assets.current(s), project)
    try:
        known, problem = trace.load(planner.project), ""
    except SmokeError as error:  # the results are worth seeing all the same
        known, problem = {}, str(error).rpartition("/")[2]
    newest = (
        select(func.max(RunTest.run_id), RunTest.test)
        .join(Run, Run.id == RunTest.run_id)
        .where(Run.project == project, Run.kind == "pipeline")
        .group_by(RunTest.test)
    )
    runs = {test: run_id for run_id, test in s.execute(newest)}
    verdicts: dict[tuple[int, str], dict[str, str]] = defaultdict(dict)
    query = select(RunTest).where(RunTest.run_id.in_(set(runs.values())))
    for t in s.scalars(query):
        verdicts[t.run_id, t.test][t.row] = t.verdict
    rows: dict[str, list[Planned]] = defaultdict(list)
    for planned in planner.plan():
        rows[planned.test.id].append(planned)
    order = ["failed", "error", "canceled", "not run", "passed", "not set up", "skipped"]
    references: dict[str, list[dict[str, Any]]] = {name: [] for name in known}
    without = []
    for id, planned_rows in rows.items():
        run_id = runs.get(id)
        found = verdicts.get((run_id, id), {}) if run_id else {}

        def entry(row: str | None, test=planned_rows[0].test, run_id=run_id, found=found):
            """`row` None: the whole test, with the worst of its rows"""
            seen = found.values() if row is None else [found[row]] if row in found else []
            return {
                "id": test.id,
                "row": row or "",
                "title": test.title,
                "component": test.component,
                "verdict": next((v for v in order if v in seen), None),
                "run": run_id,
            }

        named = [planned.test.references for planned in planned_rows]
        shared = [name for name in named[0] if all(name in names for names in named)]
        for reference in shared:
            references.setdefault(reference, []).append(entry(None))
        for planned in planned_rows:  # a project can give a reference to only one row
            for reference in planned.test.references:
                if reference not in shared:
                    references.setdefault(reference, []).append(entry(planned.row))
        if not any(named):
            without.append(entry(None))
    links = planner.project.reference_links
    patterns = [source.ids for source in planner.project.requirements.values()]
    return {
        "references": [
            {
                "name": name,
                "link": link(name, links),
                "title": known[name].title if name in known else "",
                "asil": known[name].asil if name in known else "",
                # A name that looks like one of the file, but is not in it
                "unknown": bool(known)
                and name not in known
                and any(trace.fits(pattern, name) for pattern in patterns),
                "tests": references[name],
            }
            for name in sorted(references)
        ],
        "without": without,
        "problem": problem,
    }
