"""Simulates the other ECUs of a bus: sends their cyclic messages, also with errors on request."""

import threading
import time
from dataclasses import dataclass
from typing import Any

import can
from cantools.database.can import Message

from ecu_smoke.can.database import Database
from ecu_smoke.can.protection import Error
from ecu_smoke.errors import SpecError


@dataclass
class _Entry:
    message: Message
    values: dict[str, Any]
    period: float
    due: float = 0.0
    active: bool = True
    error: Error | None = None
    left: int | None = None  # wrong frames that are still to be sent. None: until further notice
    jump: int = 0
    counter: int | None = None  # the last one that was sent


class Restbus:
    """One thread sends everything. Other threads only change what it sends next."""

    def __init__(self, database: Database, bus: can.BusABC, switches_rate: bool = False) -> None:
        self.bus = bus  # replaced after a restart of the channel
        self._switches_rate = switches_rate
        self.send_errors = 0
        self.problem = ""  # why it had to stop
        self._database = database
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._entries = {
            m.name: _Entry(m, database.initial(m), m.cycle_time / 1000)
            for m in database.received
            if m.cycle_time
        }
        for name in self._entries.keys() & database.protection.keys():
            protection = database.protection[name]
            protection.protect(bytes(protection.message.length), protection.lowest)  # does it work?

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        now = time.perf_counter()
        for number, entry in enumerate(self._entries.values()):
            entry.due = now + number * 0.001  # not all at the same moment
        self._thread = threading.Thread(target=self._run, name="restbus", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    def _entry(self, name: str) -> _Entry:
        if name not in self._entries:
            self._database.message(name)
            raise SpecError(f"{name} is not a cyclic message that the ECU receives")
        return self._entries[name]

    def initial(self, message: str, signal: str) -> Any:
        self._database.signal(message, signal)
        return self._database.initial(self._entry(message).message)[signal]

    def set_signal(self, message: str, signal: str, value: Any, raw: bool = False) -> None:
        entry = self._entry(message)
        definition = self._database.signal(message, signal)
        if raw:
            value = definition.raw_to_scaled(value, decode_choices=False)
        with self._lock:
            values = entry.values | {signal: value}
            try:
                entry.message.encode(values, strict=not raw)
            except Exception as error:  # cantools raises many types
                raise SpecError(f"{message}.{signal} = {value}: {error}") from error
            entry.values = values

    def set_active(self, message: str, active: bool) -> None:
        with self._lock:
            self._entry(message).active = active

    def corrupt(
        self,
        message: str,
        error: Error | None,
        frames: int | None = None,
        jump: int | None = None,
    ) -> None:
        """`frames`: how many are wrong, and then the message is right again. `jump`: how far the
        counter goes with each wrong frame. None: half of its range, which no receiver accepts."""
        entry = self._entry(message)
        self._database.can_be_wrong(message, error)
        protection = self._database.protection.get(message)
        with self._lock:
            entry.error, entry.left = error, frames
            entry.jump = jump or (protection.span // 2 if protection else 0)

    def period(self, message: str) -> float:
        return self._entry(message).period

    def is_corrupt(self, message: str) -> bool:
        return self._entry(message).error is not None

    def _frame(self, entry: _Entry) -> can.Message:
        protection, error = self._database.protection.get(entry.message.name), entry.error
        data = entry.message.encode(entry.values, strict=False)
        if protection:
            if error != "counter" or entry.counter is None:
                steps = entry.jump if error == "counter_jump" else 1
                entry.counter = protection.next(entry.counter, steps)
            data = protection.protect(data, entry.counter, error)
        if error == "length":
            data = data[:-1]
        if error and entry.left is not None:
            entry.left -= 1
            if entry.left <= 0:
                entry.error = None
        return can.Message(
            arbitration_id=entry.message.frame_id,
            is_extended_id=entry.message.is_extended_frame,
            is_fd=entry.message.is_fd,
            bitrate_switch=entry.message.is_fd and self._switches_rate,
            data=data,
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            now = time.perf_counter()
            with self._lock:
                due = [e for e in self._entries.values() if e.due <= now]
                try:
                    frames = [self._frame(e) for e in due if e.active]
                except SpecError as error:  # from the checksum of the project
                    self.problem = str(error)
                    return
                for entry in due:
                    entry.due += entry.period
                    if entry.due < now:  # the PC was busy: no burst to catch up
                        entry.due = now + entry.period
                next_due = min((e.due for e in self._entries.values()), default=now + 0.1)
            for frame in frames:
                try:
                    self.bus.send(frame)
                except can.CanError, OSError, ValueError:
                    self.send_errors += 1
            self._stop.wait(max(0.0, next_due - time.perf_counter()))
