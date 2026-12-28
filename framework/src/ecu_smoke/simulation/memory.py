"""Fault memory of the simulated ECU, a small part of what the DEM of AUTOSAR does."""

from dataclasses import dataclass, field

from ecu_smoke.simulation.config import Monitor
from ecu_smoke.uds.dtc import BITS

FAILED, THIS_CYCLE, PENDING, CONFIRMED = 0x01, 0x02, 0x04, 0x08
NOT_SINCE_CLEAR, SINCE_CLEAR, NOT_THIS_CYCLE, WARNING = 0x10, 0x20, 0x40, 0x80
NEW = NOT_SINCE_CLEAR | NOT_THIS_CYCLE
assert set(BITS.values()) == {1 << n for n in range(8)}


@dataclass
class Event:
    monitor: Monitor
    status: int = NEW
    debounce: float = 0.0  # seconds that the current result is there
    seen: bool | None = None  # last raw result
    failed_cycles: int = 0
    healed: int = 0
    aged: int = 0
    stored: bool = False
    frame: list[tuple[int, bytes]] = field(default_factory=list)


class FaultMemory:
    def __init__(self, monitors: list[Monitor], size: int, defects: set[str]) -> None:
        self.events = {m.dtc: Event(m) for m in monitors}
        self.recording = True
        self._size = size
        self._defects = defects

    def report(self, dtc: int, failed: bool, elapsed: float, frame) -> None:
        event = self.events[dtc]
        event.debounce = event.debounce + elapsed if event.seen == failed else 0.0
        event.seen = failed
        limit = 0.0 if "no-debounce" in self._defects else event.monitor.debounce
        if event.debounce < limit or not self.recording:
            return
        if failed:
            self._failed(event, frame)
        else:
            event.status &= ~(FAILED | NOT_SINCE_CLEAR | NOT_THIS_CYCLE)

    def freeze(self, dtc: int) -> None:
        """The conditions of the monitor are not met: its result does not count."""
        self.events[dtc].debounce, self.events[dtc].seen = 0.0, None

    def _failed(self, event: Event, frame) -> None:
        if not event.status & THIS_CYCLE:
            event.failed_cycles += 1
            event.healed = event.aged = 0
        event.status |= FAILED | THIS_CYCLE | PENDING | SINCE_CLEAR
        event.status &= ~(NOT_SINCE_CLEAR | NOT_THIS_CYCLE)
        if event.failed_cycles >= event.monitor.confirm and not event.stored and self._room(event):
            event.stored = True
            event.frame = frame()
            event.status |= CONFIRMED | WARNING

    def _room(self, event: Event) -> bool:
        stored = [e for e in self.events.values() if e.stored]
        if len(stored) < self._size:
            return True
        least = max(stored, key=lambda e: e.monitor.priority)
        if least.monitor.priority <= event.monitor.priority or "no-displacement" in self._defects:
            return False
        least.stored, least.frame = False, []
        least.status &= ~(CONFIRMED | WARNING)
        return True

    def new_cycle(self) -> None:
        for event in self.events.values():
            tested = not event.status & NOT_THIS_CYCLE
            if tested and not event.status & THIS_CYCLE:
                event.status &= ~PENDING
                event.failed_cycles = 0
                if event.status & WARNING:
                    event.healed += 1
                    if event.healed >= event.monitor.heal:
                        event.status &= ~WARNING
                elif event.stored and "no-ageing" not in self._defects:
                    event.aged += 1
                    if event.aged >= event.monitor.age:
                        event.stored, event.frame = False, []
                        event.status &= ~CONFIRMED
            event.status = (event.status & ~(THIS_CYCLE | FAILED)) | NOT_THIS_CYCLE
            event.debounce, event.seen = 0.0, None
        if "loses-dtcs" in self._defects:
            self.clear()

    def clear(self, dtc: int = 0xFFFFFF) -> bool:
        """False: there is no such DTC."""
        if dtc != 0xFFFFFF and dtc not in self.events:
            return False
        for event in self.events.values():
            if dtc in (0xFFFFFF, event.monitor.dtc):
                self.events[event.monitor.dtc] = Event(event.monitor)
        return True

    def with_status(self, mask: int) -> list[tuple[int, int]]:
        return [(d, e.status) for d, e in self.events.items() if e.status & mask]
