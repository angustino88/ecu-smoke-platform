"""The simulated ECU: a thread that behaves like the software of a small body controller."""

import threading
import time
from pathlib import Path

import can
import isotp

from ecu_smoke.can.database import Database
from ecu_smoke.can.protection import PROFILES
from ecu_smoke.errors import CheckFailed
from ecu_smoke.simulation.config import EcuConfig, Received
from ecu_smoke.simulation.diagnostics import UdsServer
from ecu_smoke.simulation.memory import FaultMemory

STEP = 0.005
RUNS_FROM = 6.0  # V


class _Input:
    """One received message"""

    def __init__(self, config: Received, now: float) -> None:
        self.config = config
        self.limit = now + config.first_timeout
        self.counter: int | None = None


class SimulatedEcu:
    def __init__(self, config: EcuConfig, folder: Path, channel: str) -> None:
        self.config = config
        self.database = Database(config.network, folder / config.network.database)
        self.defects: set[str] = set()
        self.memory = FaultMemory(config.monitors, config.memory_size, self.defects)
        self.stored: dict[int, bytes] = {}  # written identifiers, kept without power
        self.variables: dict[str, float] = dict(config.variables)
        self.lock = threading.RLock()
        self._channel = channel
        # What the devices of the bench do to it
        self.voltage = 0.0
        self.shorted = False
        self.wake_line = False
        self.running = False
        self.asleep = False
        self.sending = True
        self.server = UdsServer(self)
        self._end = threading.Event()

    def broken(self, defect: str) -> bool:
        return defect in self.defects

    @property
    def current(self) -> float:
        if self.voltage < RUNS_FROM:
            return 0.0
        if self.asleep:
            return self.config.sleep_current
        return 4.0 if self.broken("high-current") else self.config.current

    # ---- Life

    def start(self) -> None:
        self._bus = can.Bus(interface="virtual", channel=self._channel)
        self._reader = can.BufferedReader()
        self._notifier = can.Notifier(self._bus, [self._reader], timeout=0.02)
        self._stack = isotp.NotifierBasedCanStack(
            self._bus,
            self._notifier,
            address=isotp.Address(txid=self.config.response_id, rxid=self.config.request_id),
            params={"tx_padding": 0xAA},
        )
        self._stack.start()
        self._thread = threading.Thread(target=self._run, name="simulated ECU", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._end.set()
        self._thread.join()
        self._stack.stop()
        self._notifier.stop()
        self._bus.shutdown()

    def _boot(self, now: float) -> None:
        self.memory.new_cycle()
        self.variables.clear()
        self.variables.update(self.config.variables)
        self.server.reset()
        self.running, self.asleep = True, False
        self._ready_at = now + self.config.start_time
        self._network_until = now + self.config.start_time + self.config.sleep_after
        self._bus_off_until, self._bus_offs = 0.0, 0
        self._due = {m.name: self._ready_at for m in self.database.sent if m.cycle_time}
        self._counters: dict[str, int] = {}
        self._inputs = {
            self.database.message(name).frame_id: (name, _Input(received, self._ready_at))
            for name, received in self.config.received.items()
        }

    def _run(self) -> None:
        before = time.monotonic()
        while not self._end.is_set():
            now = time.monotonic()
            with self.lock:
                if self.voltage < RUNS_FROM:
                    self.running = False
                    self._forget_messages()
                elif not self.running:
                    self._boot(now)
                elif now >= self._ready_at:
                    self._work(now, now - before)
                else:
                    self._forget_messages()
            before = now
            self._end.wait(STEP)

    def _forget_messages(self) -> None:
        while self._reader.get_message(timeout=0):
            pass
        self._stack.clear_rx_queue()

    def _work(self, now: float, elapsed: float) -> None:
        self._receive(now)
        self._network(now)
        if self.asleep:
            return
        for name, item in self._inputs.values():
            self._supervise(name, item, now, elapsed)
        self._monitor(elapsed)
        self._bus_off(now)
        if now >= self._bus_off_until:
            self._send(now)
        self.server.tick()
        self._diagnostics()

    # ---- Communication

    def _receive(self, now: float) -> None:
        managers = {
            self.database.message(name).frame_id for name in self.config.network.network_management
        }
        self._functional: list[bytes] = getattr(self, "_functional", [])
        while message := self._reader.get_message(timeout=0):
            if self.shorted:
                continue
            if message.arbitration_id in managers:
                self._network_until = now + self.config.sleep_after
            if message.arbitration_id == self.config.functional_id and not self.asleep:
                size = message.data[0]
                self._functional.append(bytes(message.data[1 : 1 + size]))
            if message.arbitration_id in self._inputs and not self.asleep:
                self._take(*self._inputs[message.arbitration_id], bytes(message.data), now)

    def _take(self, name: str, item: _Input, data: bytes, now: float) -> None:
        definition = self.database.message(name)
        config = item.config
        protection = self.config.network.protection.get(name)
        if len(data) != definition.length:
            return
        raw = definition.decode(data, decode_choices=False, scaling=False)
        if protection and not self.broken("accepts-wrong-checksum"):
            counter, item.counter = item.counter, raw[protection.counter]
            try:
                self.database.verify(definition, [data])
            except CheckFailed:
                return
            if counter == item.counter:
                return
        item.limit = now + config.timeout
        if raw[config.signal] == config.invalid_raw and not self.broken("ignores-invalid"):
            self.variables[config.variable] = config.substitute
        else:
            values = definition.decode(data, decode_choices=False)
            self.variables[config.variable] = values[config.signal]

    def _supervise(self, name: str, item: _Input, now: float, elapsed: float) -> None:
        late = now > item.limit and not self.broken("ignores-timeout")
        if late:
            self.variables[item.config.variable] = item.config.substitute
        if item.config.dtc is not None:
            self.memory.report(item.config.dtc, late, elapsed, lambda: [])

    def _network(self, now: float) -> None:
        if self.wake_line:
            self._network_until = now + self.config.sleep_after
        if now > self._network_until and self.server.session == 1:
            self.asleep = not self.broken("never-sleeps")
        elif self.asleep:
            self.asleep = False
            for _, item in self._inputs.values():
                item.limit = now + item.config.first_timeout
            self._due = dict.fromkeys(self._due, now)

    def _bus_off(self, now: float) -> None:
        if self.shorted and now >= self._bus_off_until:
            self._bus_offs += 1
            short = self._bus_offs < self.config.bus_off_count
            wait = self.config.bus_off_short if short else self.config.bus_off_long
            if self.broken("no-bus-off-recovery"):
                wait = 3600
            self._bus_off_until = now + wait
        elif not self.shorted and now >= self._bus_off_until:
            self._bus_offs = 0
        if self.config.bus_off_dtc is not None:
            failed = self._bus_offs >= self.config.bus_off_count
            self.memory.report(self.config.bus_off_dtc, failed, STEP, lambda: [])

    def _send(self, now: float) -> None:
        for name, due in self._due.items():
            if now < due or not self.sending:
                continue
            definition = self.database.message(name)
            slower = 1.6 if self.broken("slow-cycle") else 1.0
            self._due[name] = max(due + definition.cycle_time / 1000 * slower, now)
            values = self.database.initial(definition)
            for sent in self.config.sent.get(name, []):
                values[sent.signal] = self.variables[sent.variable]
            protection = self.config.network.protection.get(name)
            if protection:
                counter = self._counters.get(name, 0)
                top = PROFILES[protection.profile].counter_max
                self._counters[name] = 0 if counter >= top else counter + 1
                values[protection.counter] = counter
            data = definition.encode(values, strict=False)
            if protection and not self.broken("wrong-checksum"):
                data = self.database.protect(definition, data)
            self._transmit(definition.frame_id, data)

    def _transmit(self, can_id: int, data: bytes) -> None:
        self._bus.send(can.Message(arbitration_id=can_id, data=data, is_extended_id=False))

    # ---- Faults

    def _monitor(self, elapsed: float) -> None:
        self.variables["Supply_Voltage"] = self.voltage
        for monitor in self.config.monitors:
            if monitor.variable is None:
                continue
            if self.voltage < monitor.needs_voltage and not self.broken("ignores-conditions"):
                self.memory.freeze(monitor.dtc)
                continue
            value = self.variables[monitor.variable]
            failed = (monitor.above is not None and value > monitor.above) or (
                monitor.below is not None and value < monitor.below
            )
            self.memory.report(
                monitor.dtc,
                failed,
                elapsed,
                lambda m=monitor: [(d, self.read_identifier(d)) for d in m.freeze_frame],
            )
            if monitor.reaction and not self.broken("no-reaction"):
                self.variables[monitor.reaction] = self.memory.events[monitor.dtc].status & 1
        if self.broken("resets"):
            self.variables["Reset_Counter"] = self.variables.get("Reset_Counter", 0) + 1

    # ---- Diagnostics

    def read_identifier(self, did: int) -> bytes:
        identifier = self.config.identifiers[did]
        if did in self.stored:
            data = self.stored[did]
        elif identifier.variable:
            data = int(self.variables[identifier.variable]).to_bytes(2)
        else:
            data = identifier.content
        return data + b"\x00" if self.broken("wrong-identifier-length") else data

    def _diagnostics(self) -> None:
        for request in self._functional:
            self._answer(request, True)
        self._functional = []
        while self._stack.available():
            self._answer(bytes(self._stack.recv()), False)

    def _answer(self, request: bytes, functional: bool) -> None:
        def pending() -> None:
            self._stack.send(bytes([0x7F, request[0], 0x78]))

        answer = self.server.handle(request, functional, pending)
        if answer is not None and not self.shorted:
            self._stack.send(answer)
        for did, variable in self.config.outputs.items():
            if did not in self.server.controlled:
                self.variables[variable] = self.config.variables[variable]
        if self.server.reset_after_answer:
            time.sleep(0.01)  # the answer goes out first
            self.running = False
