"""What an operator needs to know: logs that a program can read, state and numbers for monitoring"""

import json
import logging
import time
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Bench, Run, Schedule, utcnow

log = logging.getLogger("app.requests")
SLOW = 2.0  # seconds
_answers: Counter[tuple[str, int]] = Counter()


class JsonLines(logging.Formatter):
    """One JSON object for each line"""

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line | getattr(record, "more", {}), ensure_ascii=False)


def set_up_logs(as_json: bool) -> None:
    handler = logging.StreamHandler()
    text = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    handler.setFormatter(JsonLines() if as_json else logging.Formatter(text))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):  # they have their own form
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True


async def watch(request: Request, call_next):
    """Gives each request a number, so that a message on the page can be found in the log."""
    number, start = uuid4().hex[:12], time.monotonic()
    more = {"request": number, "method": request.method, "path": request.url.path}
    try:
        response = await call_next(request)
    except Exception:
        _answers[request.method, 500] += 1
        log.exception("%s %s %s", number, request.method, request.url.path, extra={"more": more})
        detail = f"The server has made a mistake. In its log, look for {number}"
        return JSONResponse({"detail": detail}, 500, {"X-Request-ID": number})
    took = time.monotonic() - start
    _answers[request.method, response.status_code] += 1
    response.headers["X-Request-ID"] = number
    waits = request.url.path.endswith("/lease")  # an agent waits here for its next run
    if response.status_code >= 500 or (took > SLOW and not waits):
        more |= {"status": response.status_code, "seconds": round(took, 3)}
        text = "%s %s %s: %s after %.1f s"
        what = (number, request.method, request.url.path, response.status_code, took)
        log.warning(text, *what, extra={"more": more})
    return response


def metrics(s: Session, online: float) -> str:
    """In the text format of Prometheus"""
    now = utcnow()
    unfinished = select(Run.state, func.count()).where(Run.state != "finished")
    states = dict(s.execute(unfinished.group_by(Run.state)).all())
    oldest = s.scalar(select(func.min(Run.created_at)).where(Run.state == "queued"))
    verdicts = s.execute(select(Run.verdict, func.count()).group_by(Run.verdict)).all()
    benches = list(s.scalars(select(Bench).where(Bench.token_hash.is_not(None))))
    lines = []

    def add(name: str, about: str, kind: str, values: dict[str, float]) -> None:
        lines.extend([f"# HELP smoke_{name} {about}", f"# TYPE smoke_{name} {kind}"])
        lines.extend(f"smoke_{name}{labels} {value:g}" for labels, value in values.items())

    waiting = (now - oldest).total_seconds() if oldest else 0
    add("runs_queued", "Runs that wait for a bench", "gauge", {"": states.get("queued", 0)})
    add("runs_running", "Runs on a bench", "gauge", {"": states.get("running", 0)})
    add("queue_oldest_seconds", "Waiting time of the oldest run", "gauge", {"": waiting})
    counts = {f'{{verdict="{v}"}}': n for v, n in verdicts if v}
    add("runs_finished_total", "Runs that have ended", "counter", counts)
    seen = {b.name: b.last_seen and (now - b.last_seen).total_seconds() < online for b in benches}
    add(
        "bench_online",
        "1: the agent answers",
        "gauge",
        {f'{{bench="{n}"}}': v or 0 for n, v in seen.items()},
    )
    blocked = {f'{{bench="{b.name}"}}': int(bool(b.blocked)) for b in benches}
    add("bench_blocked", "1: nothing runs there until somebody has looked at it", "gauge", blocked)
    broken = s.scalar(select(func.count()).select_from(Schedule).where(Schedule.problem != ""))
    add("schedules_broken", "Schedules whose last start did not work", "gauge", {"": broken or 0})
    answers = {f'{{method="{m}",status="{c}"}}': n for (m, c), n in sorted(_answers.items())}
    add("requests_total", "Answers of this server process", "counter", answers)
    return "\n".join(lines) + "\n"
