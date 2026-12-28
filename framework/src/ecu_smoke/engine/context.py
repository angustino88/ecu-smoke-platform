"""What a step can use while it runs."""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from ecu_smoke.errors import BenchError, Canceled, CheckFailed, SmokeError
from ecu_smoke.spec.types import format_duration

if TYPE_CHECKING:
    from ecu_smoke.bench import Bench
    from ecu_smoke.can.channel import CanChannel, Frame
    from ecu_smoke.steps.base import NumberCheck

POLL = 0.01


class Context:
    def __init__(
        self,
        bench: Bench,
        build: dict[str, Any] | None = None,
        cancel: threading.Event | None = None,
        log: Callable[[str], None] | None = None,
        ask: Callable[[str, float, threading.Event], tuple[bool, str]] | None = None,
    ) -> None:
        self.bench = bench
        self.project = bench.project
        self.build = build or {}
        self.cancel = cancel or threading.Event()
        self.log = log or (lambda text: None)
        self._ask = ask
        self.powered_at = float("-inf")
        self.start_test(float("inf"))

    def start_test(self, timeout: float) -> None:
        self.saved: dict[str, Any] = {}
        self._undo: list[tuple[str, Callable[[], Any], bool]] = []
        self._timeout = timeout
        self._deadline = time.monotonic() + timeout

    @contextmanager
    def nested(self) -> Iterator[None]:
        """A test within a stage: it has own saved values, own changes to undo and own time."""
        kept = self.saved, self._undo, self._timeout, self._deadline
        try:
            yield
        finally:
            self.saved, self._undo, self._timeout, self._deadline = kept

    def ask(self, message: str, timeout: float) -> tuple[bool, str]:
        """Whether the answer is Yes, and who has answered. The waiting time does not count."""
        if not self._ask:
            raise BenchError("there is nobody to ask in this run")
        start = time.monotonic()
        try:
            return self._ask(message, timeout, self.cancel)
        finally:
            self._deadline += time.monotonic() - start

    def start_teardown(self) -> None:
        """A test that ran out of time still gets time to tidy up."""
        self._deadline = max(self._deadline, time.monotonic() + 30)

    # ---- Time

    def alive(self) -> None:
        if self.cancel.is_set():
            raise Canceled("the run was canceled")
        if time.monotonic() > self._deadline:
            raise BenchError(f"the test takes longer than {format_duration(self._timeout)}")

    def sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.alive()
            self.cancel.wait(min(left, 0.2))
        self.alive()

    # ---- Clean up

    def undo(self, what: str, action: Callable[[], Any], memory: bool = False) -> None:
        """Runs at the end of the test, the last one first, also after an error.

        `memory`: only makes sense while the ECU keeps its RAM, so a power cycle removes it.
        """
        self._undo.append((what, action, memory))

    def clean_up(self) -> list[str]:
        """What could not be cleaned up"""
        problems = []
        while self._undo:
            what, action, _ = self._undo.pop()
            try:
                action()
            except SmokeError as error:
                problems.append(f"{what}: {error}")
        return problems

    # ---- Power

    def power_on(self, rails: list[str] | None) -> None:
        self.bench.power_on(rails)
        self.powered_at = time.monotonic()
        self.bench.reconnect_debugger()

    def power_off(self, rails: list[str] | None) -> None:
        self.bench.power_off(rails)
        self._undo = [entry for entry in self._undo if not entry[2]]

    # ---- Checks

    def expect[T](
        self,
        what: str,
        read: Callable[[], T | None],
        accepts: Callable[[T], bool],
        within: float,
        holds: float,
        show: Callable[[T], str] = str,
    ) -> str:
        """Reads until the value is right, at most `within`. Then it must stay right for `holds`."""
        start = time.monotonic()
        right_since: float | None = None
        while True:
            value = read()
            now = time.monotonic()
            right = value is not None and accepts(value)
            if right:
                right_since = now if right_since is None else right_since
                if now - right_since >= holds:
                    after = format_duration(round(right_since - start, 3))
                    return f"{show(value)} after {after}"
            elif right_since is not None and now - start > within:
                held = format_duration(round(now - right_since, 3))
                raise CheckFailed(f"{what} changed to {show(value)} after {held}")
            else:
                right_since = None
                if now - start > within:
                    found = "nothing was received" if value is None else f"is {show(value)}"
                    limit = f" after {format_duration(within)}" if within else ""
                    raise CheckFailed(f"{what}: {found}{limit}")
            self.sleep(POLL)

    def expect_number(
        self, check: NumberCheck, what: str, read: Callable[[], float | None], unit: str = ""
    ) -> str:
        def show(value: float) -> str:
            return f"{value:.6g} {unit}".rstrip()

        try:
            return self.expect(what, read, check.accepts, check.within, check.holds, show)
        except CheckFailed as error:
            raise CheckFailed(f"{error}, expected {check.wanted()} {unit}".rstrip()) from error

    def wait_for_frame(
        self, channel: CanChannel, message: str, since: float, end: float
    ) -> Frame | None:
        while True:
            self.alive()
            left = end - time.monotonic()
            frame = channel.wait_for_frame(message, since, min(max(left, 0), 0.2))
            if frame:
                return frame if frame.seen <= end else None
            if left <= 0:
                return None
