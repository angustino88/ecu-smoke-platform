"""Simulates the other ECUs of a bus: sends their cyclic messages, also with errors on request."""

import threading
import time
from dataclasses import dataclass
from typing import Any, Literal

import can
from cantools.database.can import Message

from ecu_smoke.can.database import Database, decode
from ecu_smoke.can.protection import PROFILES
from ecu_smoke.errors import SpecError

type Corruption = Literal["checksum", "counter", "length"]


@dataclass
class _Entry:
    message: Message
    values: dict[str, Any]
    period: float
    due: float = 0.0
    active: bool = True
    corruption: Corruption | None = None
    counter: int = 0


class Restbus:
    """One thread sends everything. Other threads only change what it sends next."""

    def __init__(self, database: Database, bus: can.BusABC) -> None:
        self.bus = bus  # replaced after a restart of the channel
        self.send_errors = 0
        self._database = database
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._entries = {
            m.name: _Entry(m, database.initial(m), m.cycle_time / 1000)
            for m in database.received
            if m.cycle_time
        }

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

    def corrupt(self, message: str, corruption: Corruption | None) -> None:
        entry = self._entry(message)
        if (
            corruption in ("checksum", "counter")
            and message not in self._database.config.protection
        ):
            raise SpecError(f"{message} has no protection in the project file")
        with self._lock:
            entry.corruption = corruption

    def _frame(self, entry: _Entry) -> can.Message:
        protection = self._database.config.protection.get(entry.message.name)
        values = dict(entry.values)
        if protection:
            values[protection.counter] = entry.counter
            if entry.corruption != "counter":
                top = PROFILES[protection.profile].counter_max
                entry.counter = 0 if entry.counter >= top else entry.counter + 1
        data = entry.message.encode(values, strict=False)
        if protection:
            data = self._database.protect(entry.message, data)
            if entry.corruption == "checksum":
                data = _break_checksum(self._database, entry.message, data)
        if entry.corruption == "length":
            data = data[:-1]
        return can.Message(
            arbitration_id=entry.message.frame_id,
            is_extended_id=entry.message.is_extended_frame,
            is_fd=entry.message.is_fd,
            data=data,
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            now = time.perf_counter()
            with self._lock:
                due = [e for e in self._entries.values() if e.due <= now]
                frames = [self._frame(e) for e in due if e.active]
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


def _break_checksum(database: Database, message: Message, data: bytes) -> bytes:
    name = database.config.protection[message.name].checksum
    values = decode(message, data)
    return message.encode(values | {name: values[name] ^ 0xFF}, strict=False)
