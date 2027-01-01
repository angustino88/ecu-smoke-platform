"""Runs one job in a process of its own, so that a crash of a driver does not end the agent.

The folder of the run is the connection to the agent: `payload.json` says what to do, `events.jsonl`
gets one line for each event, `control.json` brings a cancel and the answers of people. Because the
events are in a file, nothing is lost while the server cannot be reached.
"""

import json
import logging
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ecu_smoke.bench import Bench
from ecu_smoke.engine.plan import Planner
from ecu_smoke.engine.runner import Runner
from ecu_smoke.errors import Canceled, CheckFailed, SmokeError, SpecError
from ecu_smoke.report import write
from ecu_smoke.spec.files import load_bench, load_project, load_tests
from ecu_smoke.spec.models import BenchConfig, Pipeline, TestFile


class Folder:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.payload = json.loads((path / "payload.json").read_text("utf-8"))
        self.cancel = threading.Event()
        self.answers: dict[str, Any] = {}
        self._number = 0
        self._questions = 0
        self._lock = threading.Lock()

    def event(self, kind: str, data: dict[str, Any]) -> None:
        with self._lock, (self.path / "events.jsonl").open("a", encoding="utf-8") as file:
            self._number += 1
            at = datetime.now(UTC).isoformat(timespec="milliseconds")
            line = {"number": self._number, "kind": kind, "at": at, "data": data}
            file.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")

    def watch(self) -> None:
        control = self.path / "control.json"
        while True:
            try:
                state = json.loads(control.read_text("utf-8"))
                self.answers = state.get("answers", {})
                if state.get("cancel"):
                    self.cancel.set()
            except OSError, ValueError:
                pass  # not there yet, or just being written
            time.sleep(0.2)

    def ask(self, message: str, timeout: float, cancel: threading.Event) -> tuple[bool, str]:
        self._questions += 1
        name = str(self._questions)
        self.event("question", {"question": name, "message": message, "timeout": timeout})
        end = time.monotonic() + timeout
        while name not in self.answers:
            if cancel.wait(0.2):
                raise Canceled("the run was canceled")
            if time.monotonic() > end:
                self.event("question_closed", {"question": name})
                raise CheckFailed("nobody has answered in time")
        answer = self.answers[name]
        return bool(answer["yes"]), answer["who"]


def find_bench(assets: Path, name: str) -> BenchConfig:
    for path in sorted((assets / "benches").glob("*.yaml")):
        bench = load_bench(path)
        if bench.bench == name:
            return bench
    raise SpecError(f"the assets have no bench {name}")


def _open(folder: Folder) -> tuple[Bench, Planner, dict[str, Any]]:
    payload = folder.payload
    assets = Path(payload["assets"])
    file = assets / "projects" / payload["project"] / "project.yaml"
    project = load_project(file, payload.get("data"), [assets / "platform"])
    more = TestFile.model_validate(payload["tests"]) if payload.get("tests") else None
    tests = load_tests(project, more)
    build = payload.get("build_values") or {}
    bench = Bench(find_bench(assets, payload["bench"]), project, folder.path)
    return bench, Planner(tests, project, build), build


def run(folder: Folder) -> dict[str, Any]:
    bench, planner, build = _open(folder)
    if folder.payload["kind"] == "check":
        found = bench.check()
        for name, text, works in found:
            folder.event("device", {"device": name, "text": text, "works": works})
        broken = [name for name, _, works in found if not works]
        return {
            "verdict": "error" if broken else "passed",
            "reason": f"no answer: {', '.join(broken)}" if broken else "",
            "devices": {name: text for name, text, _ in found},
        }
    pipeline = Pipeline.model_validate(folder.payload["pipeline"])
    stages = planner.plan_pipeline(pipeline, folder.payload.get("variables"), bench.config)
    for stage in stages:
        if stage.status == "invalid":
            raise SpecError(f"stage {stage.stage.name}: {stage.reason}")
    runner = Runner(bench, planner.tests, build, folder.cancel, folder.event, folder.ask)
    result = runner.run_pipeline(stages)
    write(result, folder.path)
    return result.as_dict() | {
        "reason": result.unsafe or result.problem or _first_reason(result),
        # Somebody has to look at the bench before the next run.
        "unsafe": bool(result.unsafe or bench.tripped),
    }


def _first_reason(result) -> str:
    wrong = ("failed", "error", "canceled", "not set up")
    return next((f"{s.id}: {s.reason}" for s in result.stages if s.verdict in wrong), "")


def make_safe(folder: Folder) -> None:
    """After a crash: opens the bench and closes it, which switches everything off."""
    bench, *_ = _open(folder)
    bench.connect()
    bench.close()


def main() -> int:
    path = Path(sys.argv[1])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    folder = Folder(path)
    if "--safe" in sys.argv:
        make_safe(folder)
        return 0
    threading.Thread(target=folder.watch, daemon=True).start()
    try:
        result = run(folder)
    except SmokeError as error:
        result = {"verdict": "error", "reason": str(error)}
    text = json.dumps(result, ensure_ascii=False, default=str)
    part = path / "outcome.part"
    part.write_text(text, encoding="utf-8")
    part.replace(path / "outcome.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
