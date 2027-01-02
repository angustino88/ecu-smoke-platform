"""Runs planned tests on a bench. Cleans up after each test and after the run, whatever happens."""

import logging
import platform
import subprocess
import threading
import time
import traceback
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import ecu_smoke
from ecu_smoke.bench import Bench
from ecu_smoke.engine.context import Context
from ecu_smoke.engine.plan import PlannedStage, PlannedStep, PlannedTest, Planner, validate
from ecu_smoke.engine.release import add_requirements, equipment, evaluate
from ecu_smoke.engine.results import RunResult, StageResult, StepResult, TestResult
from ecu_smoke.errors import BenchError, Canceled, CheckFailed, SmokeError
from ecu_smoke.spec import trace
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.variables import resolve
from ecu_smoke.steps import steps as all_steps

log = logging.getLogger(__name__)
PACKAGES = ["python-can", "cantools", "can-isotp", "udsoncan", "pyvisa", "nidaqmx"]
PACKAGES += ["lauterbach-trace32-rcl", "paramiko"]

type Result = TestResult | StageResult
type Listener = Callable[[str, dict[str, Any]], None]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def environment() -> dict[str, str]:
    """Programs that can change a result"""
    found = {"python": platform.python_version(), "system": platform.platform()}
    for name in PACKAGES:
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            continue
    return found


def revision(folder: Path) -> str:
    """Commit of the test files, and whether somebody has changed them since. Empty: not in Git"""
    command = ["git", "-C", str(folder), "describe", "--always", "--abbrev=12", "--dirty"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)
    except OSError, subprocess.TimeoutExpired:
        return ""
    commit, changed = done.stdout.strip(), "-dirty"
    return commit.replace(changed, ", with changes that are not in Git")


@contextmanager
def _run_log(bench: Bench) -> Iterator[None]:
    """`run.log` next to the report: what happened, with the time of day"""
    if not bench.output:
        yield
        return
    bench.output.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(bench.output / "run.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d  %(message)s", "%H:%M:%S"))
    root = logging.getLogger("ecu_smoke")
    level = root.level
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    try:
        yield
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
        handler.close()


def _verdict(error: Exception) -> str:
    if isinstance(error, CheckFailed):
        return "failed"
    return "canceled" if isinstance(error, Canceled) else "error"


def _reason(error: Exception) -> str:
    if isinstance(error, SmokeError):
        return str(error)
    last = traceback.extract_tb(error.__traceback__)[-1]
    return f"{type(error).__name__}: {error} ({last.filename}:{last.lineno})"


class Runner:
    """`listener` gets each event while the run goes on: stage_started, test_started, step,
    test_finished, stage_finished."""

    def __init__(
        self,
        bench: Bench,
        tests: TestSet,
        build: dict[str, Any] | None = None,
        cancel: threading.Event | None = None,
        listener: Listener | None = None,
        ask: Callable[[str, float, threading.Event], tuple[bool, str]] | None = None,
    ) -> None:
        self.bench = bench
        self.tests = tests
        self.build = bench.project.build | (build or {})
        self._listener = listener or (lambda kind, data: None)
        self._lines: list[str] = []
        self._lost = ""  # a device without which the run cannot go on
        self.ctx = Context(bench, self.build, cancel, self._lines.append, ask)
        # Before the run, so that a wrong file is found before the ECU gets power
        self._requirements = trace.load(bench.project)
        planner = Planner(tests, bench.project, build, bench.databases)
        release = bench.project.release
        self._everything = planner.plan(bench.config) if self._requirements else []
        self._expected = planner.plan(bench.config, release.level) if release else []

    def _emit(self, kind: str, data: dict[str, Any]) -> None:
        place = " ".join(filter(None, [data.get("stage"), data.get("test")]))
        if kind == "step":
            texts = [f"{data['text']}", f"{data['verdict'] or 'group'}", f"{data['detail']}"]
            log.info("%s | %s", place, " | ".join(filter(None, texts)))
            for line in data["log"]:
                log.info("%s |     %s", place, line)
        elif kind.endswith("_finished"):
            log.info(
                "%s | %s in %.3f s %s", place, data["verdict"], data["duration"], data["reason"]
            )
        self._listener(kind, data)

    def run(self, planned: Iterable[PlannedTest]) -> RunResult:
        with _run_log(self.bench), self._connected() as result:
            self._tests(planned, result)
        return self._judge(result)

    def self_test(self, planned: PlannedTest) -> RunResult:
        """Of the bench. It says nothing about the software, so nothing about a release either."""
        with _run_log(self.bench), self._connected() as result:
            self._tests([planned], result)
        return result

    def run_pipeline(self, stages: Iterable[PlannedStage]) -> RunResult:
        with _run_log(self.bench), self._connected() as result:
            good, canceled = True, False
            for planned in stages:
                stage = StageResult(planned.stage.name)
                result.stages.append(stage)
                wanted = {"success": good, "failure": not good, "always": True}[planned.stage.when]
                if result.problem:
                    stage.reason = result.problem
                elif canceled:
                    stage.verdict, stage.reason = "canceled", "the run was canceled"
                elif not wanted:
                    stage.reason = f"runs only after {planned.stage.when}"
                elif planned.status != "ready":
                    stage.verdict, stage.reason, good = planned.status, planned.reason, False
                else:
                    tests = sum(len(step.tests or []) for step in planned.steps)
                    self._emit("stage_started", {"stage": stage.id, "tests": tests})
                    self._stage(planned, stage, result)
                    canceled = stage.verdict == "canceled"
                    good = good and stage.verdict == "passed"
                self._emit("stage_finished", _short(stage))
        return self._judge(result)

    def _judge(self, result: RunResult) -> RunResult:
        """What the run means for the requirements and for a release"""
        project = self.bench.project
        if self._requirements:
            add_requirements(result, project, self._requirements, self._everything)
        if project.release:
            result.release = evaluate(result, project.release, self._expected)
        return result

    @contextmanager
    def _connected(self) -> Iterator[RunResult]:
        result = RunResult(
            project=self.bench.project.project,
            bench=self.bench.config.bench,
            started=_now(),
            build={k: str(v) for k, v in self.build.items()},
            tests_version=", ".join(f"{i.name} {i.version}" for i in self.tests.info),
            framework=ecu_smoke.__version__,
            simulated=self.bench.simulation is not None,
            environment=environment(),
            components={k: v for i in self.tests.info for k, v in i.components.items()},
            layers=[
                {"key": x.key, "name": x.info.name, "version": x.info.version, "team": x.info.team}
                for x in self.tests.layers
            ],
            links=self.bench.project.reference_links,
            equipment=equipment(self.bench.config, datetime.now(UTC).date()),
        )
        if commit := revision(self.bench.project.folder):
            result.environment["test files"] = commit
        start = time.monotonic()
        try:
            try:
                self.bench.connect()
                result.devices = {d.name: d.identify() for d in self.bench.devices.values()}
                result.devices |= {n: b.identify() for n, b in self.bench.buses.items()}
            except Exception as error:
                result.problem = _reason(error)
            yield result
        finally:
            self.bench.close()
        result.unsafe = "; ".join(self.bench.unsafe)
        # A run that had to stop is never passed, also if it was between two tests.
        stopped = self.bench.tripped or self._lost
        found = {s.verdict for s in result.stages} | {t.verdict for t in result.tests}
        if stopped and not found & {"failed", "error"}:
            result.problem = result.problem or stopped
        if self.bench.supervision:
            result.supply = self.bench.supervision.measurements()
        result.duration = round(time.monotonic() - start, 3)

    def _stage(self, planned: PlannedStage, stage: StageResult, result: RunResult) -> None:
        stage.started = _now()
        begin = time.monotonic()
        for _ in range(planned.stage.retries + 1):
            stage.attempts += 1
            stage.verdict, stage.reason = "passed", ""
            self._start = begin
            self.ctx.start_test(planned.stage.timeout)
            try:
                for step in planned.steps:
                    if step.name == "suite.run":
                        with self.ctx.nested():
                            self._suite(step, stage, result)
                        self._start = begin
                    else:
                        self._steps([step], stage, "steps", 0)
                if error := self.bench.protected():
                    raise error  # also after the last step
            except Exception as error:
                error = self.bench.protected() or error
                stage.verdict, stage.reason = _verdict(error), _reason(error)
            stage.warnings += self.ctx.clean_up() + self._end_session()
            if stage.verdict in ("passed", "canceled") or self.bench.tripped:
                break
        stage.duration = round(time.monotonic() - begin, 3)

    def _suite(self, step: PlannedStep, stage: StageResult, result: RunResult) -> None:
        tests = self._tests(step.tests, result, stage.id)
        found = [t.verdict for t in tests]
        shown = StepResult(step.name, *step.text, 0, "steps", "passed")
        shown.detail = ", ".join(f"{found.count(v)} {v}" for v in dict.fromkeys(found))
        stage.steps.append(shown)
        try:
            for verdict, error in (
                ("canceled", Canceled("the run was canceled")),
                ("failed", CheckFailed(f"tests: {shown.detail}")),
                ("error", BenchError(f"tests: {shown.detail}")),
            ):
                if verdict in found:
                    shown.verdict = verdict
                    raise error
            if "passed" not in found:
                shown.verdict = "error"
                raise BenchError("not one test could run, see the reasons")
        finally:
            self._emit("step", _place(stage) | vars(shown))

    def _tests(
        self, planned: Iterable[PlannedTest], result: RunResult, stage: str = ""
    ) -> list[TestResult]:
        stop, stop_verdict = result.problem or self.bench.tripped or self._lost, "not run"
        tests = []
        for item in planned:
            test = TestResult(
                item.test.id, item.row, item.test.title, item.test.component, item.test.level, stage
            )
            test.references, test.tags = item.test.references, item.test.tags
            test.status, test.methods = item.test.status, list(item.test.methods)
            test.owner, test.layer, test.adjusted = item.test.owner, item.layer, item.adjusted
            tests.append(test)
            result.tests.append(test)
            if item.status != "ready":
                test.verdict = "error" if item.status == "invalid" else item.status
                test.reason = item.reason
            elif stop:
                test.verdict, test.reason = stop_verdict, stop
            else:
                self._emit("test_started", _short(test))
                self._test(item, test)
                if test.verdict == "canceled":
                    stop, stop_verdict = test.reason, "canceled"
                elif self.bench.tripped or self._lost:
                    stop = self.bench.tripped or self._lost
                elif test.component in self.tests.gates and test.verdict in ("failed", "error"):
                    stop = f"{item.key} has {test.verdict}, so the rest was not started"
            self._emit("test_finished", _short(test))
        return tests

    def _test(self, item: PlannedTest, test: TestResult) -> None:
        test.started = _now()
        self._start = time.monotonic()
        self.ctx.start_test(item.test.timeout)
        self.bench.repair()
        test.verdict = "passed"
        for phase in ("setup", "steps", "teardown"):
            if phase == "teardown":
                if test.verdict == "canceled" or self.bench.tripped:
                    continue
                self.ctx.start_teardown()
            elif test.verdict != "passed":
                continue
            if phase == "steps":
                self.ctx.begun_at = time.monotonic()
            try:
                self._steps(getattr(item, phase), test, phase, 0)
                if error := self.bench.protected():
                    raise error  # also after the last step
            except Exception as error:
                error = self.bench.protected() or error
                verdict, reason = _verdict(error), _reason(error)
                if test.verdict == "passed" and verdict != "canceled":
                    test.evidence = self.bench.snapshot()
                if phase == "setup" and verdict == "failed":
                    reason = f"before the test: {reason}"
                if test.verdict == "passed":
                    test.verdict, test.reason = verdict, reason
                else:
                    test.warnings.append(f"teardown: {reason}")
        test.warnings += self.ctx.clean_up()
        test.warnings += self._end_session()
        if self.bench.tripped and test.verdict == "passed":
            test.verdict, test.reason = "failed", self.bench.tripped
        blind = self.bench.supervision and self.bench.supervision.blind
        if (test.verdict == "error" or blind) and not self.bench.tripped:
            notes, self._lost = self.bench.recover()
            test.warnings += notes
        test.duration = round(time.monotonic() - self._start, 3)

    def _end_session(self) -> list[str]:
        if not self.bench.project.uds:
            return []
        try:
            self.bench.uds.keep_alive(False)
        except SmokeError as error:
            return [str(error)]
        return []

    def _steps(self, steps: list[PlannedStep], test: Result, phase: str, depth: int) -> None:
        for step in steps:
            self.ctx.alive()
            if step.children or step.name in ("group", "repeat"):
                for number in range(step.times):
                    count = f" ({number + 1} of {step.times})" if step.name == "repeat" else ""
                    title = StepResult(step.name, step.text[0] + count, "", depth, phase, "passed")
                    title.start = round(time.monotonic() - self._start, 3)
                    test.steps.append(title)
                    self._emit("step", _place(test) | vars(title) | {"verdict": ""})
                    try:
                        self._steps(step.children, test, phase, depth + 1)
                    except Exception as error:
                        title.verdict = _verdict(error)
                        raise
                    finally:
                        now = time.monotonic() - self._start
                        title.duration = round(now - title.start, 3)
            else:
                self._step(step, test, phase, depth)

    def _step(self, step: PlannedStep, test: Result, phase: str, depth: int) -> None:
        result = StepResult(step.name, *step.text, depth, phase, "passed")
        test.steps.append(result)
        self._lines.clear()
        self.ctx.measurements = []
        if all_steps()[step.name].slow:
            self._emit("step_started", _place(test) | {"text": result.text, "depth": depth})
        start = time.monotonic()
        try:
            model = step.model
            if model is None:
                args = resolve(step.args, {"saved": self.ctx.saved}, keep_saved=False)
                model = validate(step.name, args)
                model.check(self.ctx.project, self.bench.databases)
                result.text, result.expected = type(model).text(args)
            result.detail = model.run(self.ctx) or ""
        except Exception as error:
            result.verdict, result.detail = _verdict(error), _reason(error)
            raise
        finally:
            result.start = round(start - self._start, 3)
            result.duration = round(time.monotonic() - start, 3)
            result.log = list(self._lines)
            result.measurements = self.ctx.measurements
            shown = vars(result) | {"measurements": [vars(m) for m in result.measurements]}
            self._emit("step", _place(test) | shown)


def _short(test: Result) -> dict[str, Any]:
    data = {k: v for k, v in vars(test).items() if k != "steps"}
    return data | _place(test)


def _place(test: Result) -> dict[str, str]:
    """Where an event belongs to"""
    if isinstance(test, StageResult):
        return {"stage": test.id}
    return {"test": f"{test.id}[{test.row}]" if test.row else test.id, "stage": test.stage}
