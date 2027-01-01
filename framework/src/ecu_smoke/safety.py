"""Protects the ECU and the devices of a bench while nobody looks.

Lines: everything that switches a line goes through it, also own steps and Python functions. It
refuses what must never be active together.

Supervision: a thread that reads voltage and current of each rail again and again, also between two
checks. It switches the ECU off if the current stays too high, and releases a line that is active
for too long.
"""

import csv
import logging
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TextIO

from ecu_smoke.drivers.base import IoDevice
from ecu_smoke.engine.measure import Curve, Measurement, measurement
from ecu_smoke.errors import BenchError, SmokeError, SpecError

if TYPE_CHECKING:
    from ecu_smoke.bench import Bench

log = logging.getLogger(__name__)


class Exclusive:
    """One command after the other, because the supervision asks a device while a test uses it."""

    def __init__(self, device: Any, lock: threading.RLock) -> None:
        self._device, self._lock = device, lock

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._device, name)
        if not callable(found):
            return found

        def one(*arguments, **more):
            with self._lock:
                return found(*arguments, **more)

        return one


class Active:
    """The lines that are active now, and since when"""

    def __init__(self, bench: Bench) -> None:
        self._bench = bench
        self._rules = bench.config.safety
        self._since: dict[str, float] = {}
        # Two lines must not pass the check at the same time. Who also needs the lock of a device
        # takes this one first.
        self.lock = threading.RLock()

    def switch(self, line: str, action: Callable[[], None]) -> None:
        with self.lock:
            if self._bench.tripped:
                raise BenchError(f"{line} stays released: {self._bench.tripped}")
            for rule in self._rules.never_together if self._rules else []:
                others = [x for x in rule.lines if x != line and x in self._since]
                if line in rule.lines and others:
                    raise SpecError(
                        f"{line} must not be active together with {others[0]}: {rule.reason}"
                    )
            self._since.setdefault(line, time.monotonic())  # also if the command gets lost
            action()

    def release(self, line: str, action: Callable[[], None]) -> None:
        with self.lock:
            action()
            self._since.pop(line, None)

    def released(self, lines: set[str]) -> None:
        with self.lock:
            for line in lines:
                self._since.pop(line, None)

    def too_long(self) -> list[tuple[str, float]]:
        """Lines that are active for longer than the bench file allows, and how long that is.
        Needs the lock until they are released, so that nobody switches one in between."""
        limits = self._rules.max_active if self._rules else {}
        with self.lock:
            now = time.monotonic()
            return [
                (line, limits[line])
                for line, since in self._since.items()
                if line in limits and now - since > limits[line]
            ]


class Lines(IoDevice):
    """An IO device as the steps see it: with the rules of the bench"""

    def __init__(self, device: IoDevice, lock: threading.RLock, active: Active) -> None:
        super().__init__(device.name, device.config, device.folder)
        self._device, self._lock, self._active = device, lock, active

    def connect(self) -> None:
        raise SpecError("only the bench connects its devices")

    def close(self) -> None:
        raise SpecError("only the bench closes its devices")

    def identify(self) -> str:
        with self._lock:
            return self._device.identify()

    @property
    def lines(self) -> set[str]:
        return self._device.lines

    def unit(self, line: str) -> str:
        return self._device.unit(line)

    def set(self, line: str, value: bool | float) -> None:
        def action() -> None:
            with self._lock:
                self._device.set(line, value)

        # An analog line at 0 counts as released too.
        (self._active.switch if value else self._active.release)(line, action)

    def set_pwm(self, line: str, frequency: float, duty: float) -> None:
        def action() -> None:
            with self._lock:
                self._device.set_pwm(line, frequency, duty)

        self._active.switch(line, action)

    def get(self, line: str) -> bool | float:
        with self._lock:
            return self._device.get(line)

    def get_pwm(self, line: str) -> tuple[float, float]:
        with self._lock:
            return self._device.get_pwm(line)

    def safe_state(self) -> None:
        with self._active.lock, self._lock:
            self._device.safe_state()
            self._active.released(self.lines)


class Supervision:
    """Looks at the supply and at the lines every `period`, and keeps the values in supply.csv."""

    def __init__(self, bench: Bench, period: float) -> None:
        self._bench, self._period = bench, period
        self._end = threading.Event()
        self._thread = threading.Thread(target=self._run, name="supervision", daemon=True)
        self._start = time.monotonic()
        self._too_high: dict[str, float] = {}  # since when
        self._curves: dict[tuple[str, str], Curve] = {}
        self._tripped: set[str] = set()
        self._silent: set[str] = set()  # rails whose supply does not answer now
        self._file: TextIO | None = None
        if bench.output:
            bench.output.mkdir(parents=True, exist_ok=True)
            # Written at once, so that it is there also after a crash
            self._file = (bench.output / "supply.csv").open("w", encoding="utf-8-sig", newline="")
            self._writer = csv.writer(self._file, lineterminator="\n")
            self._writer.writerow(["time in s", "rail", "voltage in V", "current in A"])

    @property
    def blind(self) -> bool:
        """A supply does not answer, so nobody looks at its current."""
        return bool(self._silent)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._end.set()
        if self._thread.is_alive():
            self._thread.join()
        if self._file:
            self._file.close()
            self._file = None

    def _run(self) -> None:
        while not self._end.wait(self._period):
            for name in self._bench.config.rails:
                self._rail(name)
            with self._bench.active.lock:
                for line, limit in self._bench.active.too_long():
                    self._bench.release_late(line, limit)
            if self._file:
                self._file.flush()

    def _rail(self, name: str) -> None:
        try:
            voltage, current = self._bench.measure(name)
        except SmokeError as error:
            if name not in self._silent:  # once, and not for each try
                log.warning("supervision: %s cannot be measured (%s)", name, error)
            self._silent.add(name)
            return
        self._silent.discard(name)
        now = time.monotonic()
        for what, value in (("voltage", voltage), ("current", current)):
            self._curves.setdefault((name, what), Curve()).add(now - self._start, value)
        if self._file:
            self._writer.writerow([f"{now - self._start:.3f}", name, voltage, current])
        rail = self._bench.config.rails[name]
        if rail.trip_current is None or current <= rail.trip_current:
            self._too_high.pop(name, None)
        elif now - self._too_high.setdefault(name, now) >= rail.trip_time:
            self._tripped.add(name)
            self._bench.trip(
                f"{name} took {current:g} A for {rail.trip_time:g} s, at most "
                f"{rail.trip_current:g} A are allowed. The bench has switched the ECU off. Look at "
                "the ECU and the wiring before the next run"
            )

    def measurements(self) -> list[Measurement]:
        """The highest voltage and current of each rail, with the curve of the whole run"""
        found = []
        for (name, what), curve in self._curves.items():
            values = [value for _, value in curve.points]
            unit = "V" if what == "voltage" else "A"
            limit = self._bench.config.rails[name].trip_current if what == "current" else None
            # It may be higher for a moment, so the limit alone does not decide.
            good = None if limit is None else name not in self._tripped
            text = f"highest {what} of {name}"
            found.append(measurement(text, max(values), unit, None, limit, curve.points, good=good))
        return found
