"""One CAN bus: sends, watches and records. Only one object opens the CAN interface."""

import statistics
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import can

from ecu_smoke.can import load
from ecu_smoke.can.database import Database, decode
from ecu_smoke.can.restbus import Restbus
from ecu_smoke.errors import BenchError, CheckFailed
from ecu_smoke.spec.models import BenchBus

KEPT = 2000  # frames of each message


@dataclass(frozen=True)
class Frame:
    time: float  # of the CAN interface, for cycle times
    seen: float  # of this PC, to compare with "now"
    data: bytes


@dataclass(frozen=True)
class TraceLine:
    """One frame of the bus, also one that this PC has sent"""

    seen: float
    received: bool
    id: int
    data: bytes


class _Monitor(can.Listener):
    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.trace: deque[TraceLine] = deque(maxlen=500)
        self.frames: dict[int, deque[Frame]] = defaultdict(lambda: deque(maxlen=KEPT))
        self.counted: list[can.Message] | None = None  # while somebody measures the load
        self.errors: deque[float] = deque(maxlen=100_000)  # when an error frame was seen

    def on_message_received(self, msg: can.Message) -> None:
        if (counted := self.counted) is not None and not msg.is_error_frame:
            counted.append(msg)
        if msg.is_error_frame:
            with self.changed:
                self.errors.append(time.monotonic())
        if msg.is_error_frame or msg.is_remote_frame:
            return
        line = TraceLine(time.monotonic(), msg.is_rx, msg.arbitration_id, bytes(msg.data))
        with self.changed:
            self.trace.append(line)
            if not msg.is_rx:
                return
            self.frames[msg.arbitration_id].append(
                Frame(msg.timestamp, time.monotonic(), bytes(msg.data))
            )
            self.changed.notify_all()

    def on_error(self, exc: Exception) -> None:
        """The notifier ends then. `CanChannel.restart` opens the bus again."""


class _LogWriter(can.Listener):
    """A notifier that stops also closes its listeners, but the log has to survive a restart."""

    def __init__(self, path: Path) -> None:
        self._writer = can.Logger(path)

    def on_message_received(self, msg: can.Message) -> None:
        self._writer(msg)

    def stop(self) -> None: ...

    def close(self) -> None:
        self._writer.stop()


class CanChannel:
    def __init__(
        self, name: str, config: BenchBus, database: Database | None, log: Path | None = None
    ) -> None:
        self.name = name
        self.config = config
        self.database = database
        self._log_path = log
        self._log: _LogWriter | None = None
        self._monitor = _Monitor()
        self.bus: can.BusABC
        self.notifier: can.Notifier
        self.restbus: Restbus | None = None
        self.on_restart: list = []

    def open(self) -> None:
        if self._log_path:
            self._log = _LogWriter(self._log_path)
        self._open_bus()
        if self.database:
            self.restbus = Restbus(self.database, self.bus, self.config.switches_rate)

    def _open_bus(self) -> None:
        config = self.config
        fd: dict[str, Any] = {"fd": True, "data_bitrate": config.data_bitrate} if config.fd else {}
        try:
            self.bus = can.Bus(
                interface=config.interface,
                channel=config.channel,
                bitrate=config.bitrate,
                receive_own_messages=True,  # so that the log has both directions
                **fd,
                **config.options,
            )
        except Exception as error:  # each interface of python-can raises its own types
            raise BenchError(f"CAN bus {self.name}: cannot open {config.interface}: {error}") from (
                error
            )
        listeners = [self._monitor, *([self._log] if self._log else [])]
        self.notifier = can.Notifier(self.bus, listeners, timeout=0.05)

    def restart(self) -> None:
        """After a bus-off, which can also stop the interface of the PC."""
        self.notifier.stop()
        self.bus.shutdown()
        self._open_bus()
        if self.restbus:
            self.restbus.bus = self.bus
        for action in self.on_restart:
            action()

    def close(self) -> None:
        if self.restbus:
            self.restbus.stop()
        self.notifier.stop()
        self.bus.shutdown()
        if self._log:
            self._log.close()

    def identify(self) -> str:
        return f"CAN {self.bus.channel_info}"

    def check(self) -> None:
        """Raises BenchError if the PC no longer receives, so that nobody blames the ECU."""
        if self.notifier.exception:
            raise BenchError(f"CAN bus {self.name} stopped receiving: {self.notifier.exception}")
        if self.restbus and self.restbus.problem:
            raise BenchError(f"CAN bus {self.name} stopped sending: {self.restbus.problem}")

    # ---- Send

    def send(
        self, can_id: int, data: bytes, extended: bool = False, fd: bool | None = None
    ) -> None:
        """`fd`: a bus with CAN FD can also carry classic frames. None: as the bus"""
        is_fd = self.config.fd if fd is None else fd
        try:
            self.bus.send(
                can.Message(
                    arbitration_id=can_id,
                    data=data,
                    is_extended_id=extended,
                    is_fd=is_fd,
                    bitrate_switch=is_fd and self.config.switches_rate,
                )
            )
        except can.CanError as error:
            raise BenchError(f"CAN bus {self.name}: cannot send 0x{can_id:X}: {error}") from error

    # ---- Watch

    def _definition(self, message: str):
        if not self.database:
            raise BenchError(f"CAN bus {self.name} has no database in the project")
        return self.database.message(message)

    def frames(self, message: str, since: float) -> list[Frame]:
        """What the ECU has sent since this moment of `time.monotonic()`."""
        self.check()
        can_id = self._definition(message).frame_id
        with self._monitor.changed:
            return [f for f in self._monitor.frames[can_id] if f.seen >= since]

    def longest_pause(self, message: str, since: float) -> float:
        """In s, also the one before the first frame and that after the last one"""
        seen = [frame.seen for frame in self.frames(message, since)]
        # Of a long time, only the last frames are there.
        start = [since] if len(seen) < KEPT else []
        return max(b - a for a, b in pairwise([*start, *seen, max(time.monotonic(), since)]))

    def wait_for_frame(self, message: str, since: float, timeout: float) -> Frame | None:
        can_id = self._definition(message).frame_id
        end = time.monotonic() + timeout
        self.check()
        with self._monitor.changed:
            while True:
                frames = self._monitor.frames[can_id]
                if frames and frames[-1].seen >= since:
                    return next(f for f in frames if f.seen >= since)
                if (left := end - time.monotonic()) <= 0:
                    return None
                self._monitor.changed.wait(left)

    def trace(self, before: float, most: int) -> list[dict[str, Any]]:
        """The last frames before a moment, with their signals, for people who look for a cause"""
        with self._monitor.changed:
            lines = [line for line in self._monitor.trace if line.seen <= before][-most:]
        result = []
        for line in lines:
            name, signals = (
                self.database.describe(line.id, line.data) if self.database else ("", {})
            )
            result.append(
                {
                    "time": round(line.seen - before, 4),
                    "bus": self.name,
                    "direction": "from ECU" if line.received else "to ECU",
                    "id": line.id,
                    "name": name,
                    "data": line.data.hex(" ").upper(),
                    "signals": signals,
                }
            )
        return result

    def decode(self, message: str, data: bytes) -> dict[str, Any]:
        definition = self._definition(message)
        if len(data) != definition.length:
            raise CheckFailed(f"{message} has {len(data)} bytes, expected {definition.length}")
        return decode(definition, data)

    def last_seen(self) -> float:
        """When the ECU has last sent any of its messages, as `time.monotonic()`."""
        self.check()
        ids = {m.frame_id for m in self.database.sent} if self.database else set()
        with self._monitor.changed:
            seen = [f[-1].seen for i, f in self._monitor.frames.items() if i in ids and f]
        return max(seen, default=float("-inf"))

    def errors(self, since: float) -> int:
        """Error frames since a moment. Anybody on the bus can send one, so they do not say who is
        wrong, but a healthy bus has none."""
        self.check()
        with self._monitor.changed:
            return sum(seen >= since for seen in self._monitor.errors)

    def errors_before(self, moment: float, seconds: float = 10.0) -> int:
        """For people who look for a cause. Also if the interface has stopped"""
        with self._monitor.changed:
            return sum(moment - seconds <= seen <= moment for seen in self._monitor.errors)

    def start_load(self) -> None:
        self.check()
        self._monitor.counted = []

    def end_load(self) -> tuple[float, float]:
        """Seconds that all frames since `start_load` have needed, and those of the ECU"""
        messages, self._monitor.counted = self._monitor.counted or [], None
        rates = self.config.bitrate, self.config.data_bitrate
        needed = [(load.seconds(m, *rates), m.is_rx) for m in messages]
        return sum(s for s, _ in needed), sum(s for s, received in needed if received)

    def received_ids(self, since: float) -> dict[int, int]:
        """IDs that the ECU has sent since this moment, and how often"""
        self.check()
        with self._monitor.changed:
            found = {i: sum(f.seen >= since for f in x) for i, x in self._monitor.frames.items()}
        return {can_id: number for can_id, number in found.items() if number}

    @staticmethod
    def cycle(frames: list[Frame]) -> tuple[float, float, float]:
        """Mean, shortest and longest distance in seconds."""
        gaps = [b.time - a.time for a, b in zip(frames, frames[1:], strict=False)]
        return statistics.fmean(gaps), min(gaps), max(gaps)
