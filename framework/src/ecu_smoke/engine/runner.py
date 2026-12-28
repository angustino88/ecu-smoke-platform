"""Runs planned tests on a bench. Cleans up after each test and after the run, whatever happens."""

import threading
import time
import traceback
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

import ecu_smoke
from ecu_smoke.bench import Bench
from ecu_smoke.engine.context import Context
from ecu_smoke.engine.plan import PlannedStep, PlannedTest, validate
from ecu_smoke.engine.results import RunResult, StepResult, TestResult
from ecu_smoke.errors import Canceled, CheckFailed, SmokeError
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.variables import resolve

type Listener = Callable[[str, dict[str, Any]], None]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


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
    """`listener` gets each event while the run goes on: test_started, step, test_finished."""

    def __init__(
        self,
        bench: Bench,
        tests: TestSet,
        build: dict[str, Any] | None = None,
        cancel: threading.Event | None = None,
        listener: Listener | None = None,
    ) -> None:
        self.bench = bench
        self.tests = tests
        self.build = bench.project.build | (build or {})
        self._emit = listener or (lambda kind, data: None)
        self._lines: list[str] = []
        self.ctx = Context(bench, self.build, cancel, self._lines.append)

    def run(self, planned: Iterable[PlannedTest]) -> RunResult:
        planned = list(planned)
        result = RunResult(
            project=self.bench.project.project,
            bench=self.bench.config.bench,
            started=_now(),
            build={k: str(v) for k, v in self.build.items()},
            tests_version=", ".join(f"{i.name} {i.version}" for i in self.tests.info),
            framework=ecu_smoke.__version__,
            simulated=self.bench.simulation is not None,
            components={k: v for i in self.tests.info for k, v in i.components.items()},
        )
        start = time.monotonic()
        stop, stop_verdict = "", "not run"
        try:
            self.bench.connect()
            result.devices = {d.name: d.identify() for d in self.bench.devices.values()}
            result.devices |= {n: b.identify() for n, b in self.bench.buses.items()}
        except Exception as error:
            result.problem = stop = _reason(error)
        try:
            for item in planned:
                test = TestResult(
                    item.test.id,
                    item.row,
                    item.test.title,
                    item.test.component,
                    item.test.level,
                )
                result.tests.append(test)
                if item.status != "ready":
                    test.verdict = "error" if item.status == "invalid" else item.status
                    test.reason = item.reason
                elif stop:
                    test.verdict, test.reason = stop_verdict, stop
                else:
                    self._emit("test_started", {"test": item.key, "title": test.title})
                    self._test(item, test)
                    if test.verdict == "canceled":
                        stop, stop_verdict = test.reason, "canceled"
                    elif test.component in self.tests.gates and test.verdict in ("failed", "error"):
                        stop = f"{item.key} has {test.verdict}, so the rest was not started"
                self._emit("test_finished", _short(test))
        finally:
            self.bench.close()
        result.duration = round(time.monotonic() - start, 3)
        return result

    def _test(self, item: PlannedTest, test: TestResult) -> None:
        test.started = _now()
        self._start = time.monotonic()
        self.ctx.start_test(item.test.timeout)
        self.bench.repair()
        test.verdict = "passed"
        for phase in ("setup", "steps", "teardown"):
            if phase == "teardown":
                if test.verdict == "canceled":
                    continue
                self.ctx.start_teardown()
            elif test.verdict != "passed":
                continue
            try:
                self._steps(getattr(item, phase), test, phase, 0)
            except Exception as error:
                verdict, reason = _verdict(error), _reason(error)
                if phase == "setup" and verdict == "failed":
                    reason = f"before the test: {reason}"
                if test.verdict == "passed":
                    test.verdict, test.reason = verdict, reason
                else:
                    test.warnings.append(f"teardown: {reason}")
        test.warnings += self.ctx.clean_up()
        test.warnings += self._end_session()
        test.duration = round(time.monotonic() - self._start, 3)

    def _end_session(self) -> list[str]:
        if not self.bench.project.uds:
            return []
        try:
            self.bench.uds.keep_alive(False)
        except SmokeError as error:
            return [str(error)]
        return []

    def _steps(self, steps: list[PlannedStep], test: TestResult, phase: str, depth: int) -> None:
        for step in steps:
            self.ctx.alive()
            if step.children or step.name in ("group", "repeat"):
                for number in range(step.times):
                    count = f" ({number + 1} of {step.times})" if step.name == "repeat" else ""
                    title = StepResult(step.name, step.text[0] + count, "", depth, phase, "passed")
                    title.start = round(time.monotonic() - self._start, 3)
                    test.steps.append(title)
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

    def _step(self, step: PlannedStep, test: TestResult, phase: str, depth: int) -> None:
        result = StepResult(step.name, *step.text, depth, phase, "passed")
        test.steps.append(result)
        self._lines.clear()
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
            key = f"{test.id}[{test.row}]" if test.row else test.id
            self._emit("step", {"test": key} | vars(result))


def _short(test: TestResult) -> dict[str, Any]:
    data = {k: v for k, v in vars(test).items() if k != "steps"}
    return data | {"test": f"{test.id}[{test.row}]" if test.row else test.id}
