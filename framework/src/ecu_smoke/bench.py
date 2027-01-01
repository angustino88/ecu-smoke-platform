"""A bench with everything that is connected to it. Tests use it, and also own scripts:

from ecu_smoke import Bench

with Bench.open("benches/my-bench.yaml", "projects/bcm/project.yaml") as bench:
    bench.power_on()
    print(bench.debugger.read("DoorCtrl_State"))
    print(bench.uds.request(bytes.fromhex("22 F1 90")))
"""

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self, cast

from ecu_smoke.can.channel import CanChannel
from ecu_smoke.can.database import load_databases
from ecu_smoke.drivers import base
from ecu_smoke.errors import BenchError, CheckFailed, NotSetUp, SmokeError, SpecError
from ecu_smoke.safety import Active, Exclusive, Lines, Supervision
from ecu_smoke.spec.files import load_bench, load_project
from ecu_smoke.spec.models import BenchConfig, Project, Rail
from ecu_smoke.uds.client import UdsClient

log = logging.getLogger(__name__)
OFF_BELOW = 1.0  # V. The capacitors of the ECU need a moment.
TRIES = 3  # to connect a lost device again
PAUSE = 1.0  # s between them. Windows needs about this long to find a USB device again.


class Bench:
    def __init__(self, config: BenchConfig, project: Project, output: Path | None = None) -> None:
        self.config = config
        self.project = project
        self.output = output
        self.simulation = None
        self.buses: dict[str, CanChannel] = {}
        self._uds: UdsClient | None = None
        self._voltages: dict[str, float] = {}  # that were set last
        self.databases = load_databases(project)
        if project.uds and project.uds.bus not in config.buses:
            raise SpecError(f"bench {config.bench} has no bus {project.uds.bus}")
        settings = {name: dict(device) for name, device in config.devices.items()}
        if config.simulation:
            from ecu_smoke.simulation.world import Simulation

            self.simulation = Simulation(config, settings)
        self.devices = {n: base.create(n, s, config.folder) for n, s in settings.items()}
        self._locks = {name: threading.RLock() for name in self.devices}
        self._there: set[str] = set()  # devices that are connected
        self._gone: set[str] = set()  # those that could not be connected again
        self.active = Active(self)
        self.supervision: Supervision | None = None
        self.tripped = ""  # why the supervision has switched the ECU off. It stays off then.
        self._late = ""  # a line that was active for too long
        self.unsafe: list[str] = []  # what could not be switched off at the end

    @classmethod
    def open(cls, bench: str | Path, project: str | Path) -> Self:
        return cls(load_bench(Path(bench)), load_project(Path(project)))

    def break_simulation(self, defects: list[str]) -> None:
        """Puts defects into the simulated ECU, to see whether the tests find them."""
        from typing import get_args

        from ecu_smoke.simulation.config import Defect

        known = get_args(Defect.__value__)
        if not self.simulation:
            raise SpecError("only a simulated ECU can have defects on request")
        if unknown := set(defects) - set(known):
            raise SpecError(f"no defect {', '.join(unknown)}. There are: {', '.join(known)}")
        self.simulation.ecu.defects.update(defects)

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(self, *_) -> None:
        self.close()

    # ---- Start and end

    def connect(self) -> None:
        """The debugger before the power supply switches anything on, as Lauterbach recommends."""
        try:
            if self.simulation:
                self.simulation.start()
            order = {"debugger": 0, "io": 1, "power": 2}
            for device in sorted(self.devices.values(), key=lambda d: order.get(d.kind, 3)):
                device.connect()
                self._there.add(device.name)
                device.safe_state()
                log.info("%s: %s", device.name, device.identify())
            for name, rail in self.config.rails.items():
                self._power(rail).switch(rail.channel, False)
                log.debug("%s is off", name)
            for name, bus in self.config.buses.items():
                path = self.output / f"{name}.blf" if self.output else None
                channel = CanChannel(name, bus, self.databases.get(name), path)
                channel.open()
                self.buses[name] = channel
            if self.project.uds:
                self._uds = UdsClient(self.buses[self.project.uds.bus], self.project.uds)
            if supervised := self.config.supervised:
                self.supervision = Supervision(self, supervised.period)
                self.supervision.start()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Switches the ECU off, then closes all devices. One that fails does not stop the rest.
        `unsafe` says what may still be on."""
        steps: list[Callable[[], Any]] = [self.supervision.stop] if self.supervision else []
        steps += [bus.restbus.stop for bus in self.buses.values() if bus.restbus]
        steps += [self._uds.close] if self._uds else []
        steps += [self._make_safe]
        steps += [bus.close for bus in self.buses.values()]
        order = {"power": 0, "io": 1, "debugger": 9}
        devices = sorted(self.devices.values(), key=lambda d: order.get(d.kind, 5))
        steps += [device.close for device in devices]
        steps += [self.simulation.stop] if self.simulation else []
        for step in steps:
            try:
                step()
            except Exception as error:  # also a device that never was connected
                log.debug("closing: %s", error)
        self.buses, self._uds = {}, None
        self._there.clear()

    def _make_safe(self) -> None:
        """Releases all lines and switches all rails off. If a device does not answer, it is
        connected again for it, because a supply that stays on can destroy an ECU overnight.

        The lines come first, so that none of them feeds an ECU without supply. Too much current
        cannot wait for them."""
        self.unsafe = []
        kinds = ["power", "io"] if self.tripped else ["io", "power"]
        for device in sorted(
            self.devices.values(), key=lambda d: kinds.index(d.kind) if d.kind in kinds else 9
        ):
            if device.name not in self._there or device.kind not in ("io", "power"):
                continue
            try:
                try:
                    self._switch_off(device)
                except Exception as error:
                    log.warning("%s does not switch off: %s", device.name, error)
                    self._connect_again(device)
            except Exception as error:
                what = self._rails_of(device) or "its lines"
                self.unsafe.append(f"{device.name} may still be on ({what}): {error}")
                log.error("NOT SAFE: %s", self.unsafe[-1])

    def _rails_of(self, device: base.Device) -> str:
        return ", ".join(name for name, r in self.config.rails.items() if r.device == device.name)

    def _switch_off(self, device: base.Device) -> None:
        with self.active.lock, self._locks[device.name]:
            device.safe_state()
            if isinstance(device, base.PowerSupply):
                for rail in self.config.rails.values():
                    if rail.device == device.name:
                        device.switch(rail.channel, False)
            elif isinstance(device, base.IoDevice):
                self.active.released(device.lines)

    def _connect_again(self, device: base.Device) -> None:
        with self.active.lock, self._locks[device.name]:
            try:
                device.close()
            except Exception as error:  # what is lost can fail in any way
                log.debug("closing %s: %s", device.name, error)
            device.connect()
            self._switch_off(device)

    def recover(self) -> tuple[list[str], str]:
        """After a test with an error: asks each device whether it is still there, and connects it
        again. What has happened, and why the run cannot go on. Empty: it can"""
        notes = []
        for device in self.devices.values():
            if device.name not in self._there or device.kind not in ("io", "power", "debugger"):
                continue
            try:
                with self.active.lock, self._locks[device.name]:
                    device.probe()
                self._gone.discard(device.name)
                continue
            except SmokeError as error:
                reason = str(error)
                log.warning("%s is lost: %s", device.name, reason)
            # One that was lost for good does not cost time after each test.
            for number in range(1 if device.name in self._gone else TRIES):
                time.sleep(PAUSE if number else 0)
                try:
                    self._connect_again(device)
                except SmokeError as error:
                    reason = str(error)
                    continue
                self._gone.discard(device.name)
                notes.append(f"{device.name} was lost and is connected again")
                break
            else:
                self._gone.add(device.name)
                notes.append(f"{device.name} is lost: {reason}")
                if device.kind == "power":
                    # Nobody could switch the ECU off any more.
                    return notes, f"the power supply {device.name} is lost: {reason}"
        return notes, ""

    def trip(self, reason: str) -> None:
        """Switches the ECU off and keeps it off for the rest of the run."""
        if self.tripped:
            return
        self.tripped = reason  # first, so that nothing is switched on again
        log.error(reason)
        self._make_safe()

    def release_late(self, line: str, limit: float) -> None:
        text = f"{line} was active for longer than {limit:g} s, so the bench has released it"
        log.warning(text)
        try:
            self.io(line).set(line, False)
        except SmokeError as error:
            text += f". That has failed: {error}"
        self._late = text

    def start_test(self) -> None:
        self._late = ""

    def protected(self) -> SmokeError | None:
        """What the supervision had to do in this test. It is the reason for all that follows."""
        if self.tripped:
            return CheckFailed(self.tripped)
        return BenchError(self._late) if self._late else None

    def repair(self) -> None:
        """Between two tests: opens a CAN interface again that has stopped."""
        for bus in self.buses.values():
            if bus.notifier.exception:
                log.warning("%s stopped: %s", bus.name, bus.notifier.exception)
                bus.restart()

    # ---- Parts

    def _one(self, kind: str, what: str):
        for device in self.devices.values():
            if device.kind == kind:
                return device
        raise NotSetUp(f"bench {self.config.bench} has no {what}")

    @property
    def debugger(self) -> base.Debugger:
        return self._one("debugger", "debugger")

    @property
    def uds(self) -> UdsClient:
        if not self.project.uds:
            raise NotSetUp("the project has no `uds`")
        if not self._uds:
            raise BenchError("the bench is not connected")
        return self._uds

    def can(self, name: str | None = None) -> CanChannel:
        """The bus with this name. Without a name: the first one of the bench"""
        name = name or next(iter(self.config.buses), "")
        if name not in self.config.buses:
            raise NotSetUp(f"bench {self.config.bench} has no bus {name}".rstrip())
        if name not in self.buses:
            raise BenchError("the bench is not connected")
        return self.buses[name]

    def io(self, line: str) -> base.IoDevice:
        for device in self.devices.values():
            if isinstance(device, base.IoDevice) and line in device.lines:
                return Lines(device, self._locks[device.name], self.active)
        raise NotSetUp(f"bench {self.config.bench} has no line {line}")

    def remote(self, name: str) -> base.RemoteHost:
        device = self.devices.get(name)
        if not isinstance(device, base.RemoteHost):
            raise NotSetUp(f"bench {self.config.bench} has no remote host {name}")
        return device

    def rail(self, name: str) -> Rail:
        if name not in self.config.rails:
            raise NotSetUp(f"bench {self.config.bench} has no rail {name}")
        return self.config.rails[name]

    def _rails(self, names: list[str] | None = None) -> list[Rail]:
        return [self.rail(n) for n in (self.config.rails if names is None else names)]

    def _power(self, rail: Rail) -> base.PowerSupply:
        device = self.devices[rail.device]
        if not isinstance(device, base.PowerSupply):
            raise SpecError(f"{rail.device} is not a power supply")
        return cast(base.PowerSupply, Exclusive(device, self._locks[device.name]))

    # ---- Power

    def set_voltage(self, name: str, voltage: float) -> None:
        """Refuses a voltage outside of the limits before anything is sent to the supply."""
        rail = self.rail(name)
        if not rail.min_voltage <= voltage <= rail.max_voltage:
            raise SpecError(
                f"{name}: {voltage:g} V is outside of its limits, "
                f"{rail.min_voltage:g} to {rail.max_voltage:g} V"
            )
        self._power(rail).set_output(rail.channel, voltage, rail.current)
        self._voltages[name] = voltage

    def set_voltage_of(self, name: str) -> float:
        """What the supply was told last"""
        return self._voltages.get(name, self.rail(name).voltage)

    def power_on(self, names: list[str] | None = None) -> None:
        for name in self.config.rails if names is None else names:
            rail = self.rail(name)
            if self.tripped:
                raise BenchError(f"{name} stays off: {self.tripped}")
            self.set_voltage(name, rail.voltage)
            self._power(rail).protect(rail.channel, rail.max_voltage)
            with self._locks[rail.device]:  # `trip` waits for it and then switches off
                if not self.tripped:
                    self._power(rail).switch(rail.channel, True)

    def power_off(self, names: list[str] | None = None, timeout: float = 10.0) -> None:
        """Returns when the measured voltage has dropped."""
        rails = self._rails(names)
        for rail in rails:
            self._power(rail).switch(rail.channel, False)
        end = time.monotonic() + timeout
        for rail in rails:
            while (voltage := self._power(rail).voltage(rail.channel)) > OFF_BELOW:
                if time.monotonic() > end:
                    raise BenchError(f"{rail.device}: still {voltage:g} V after switching off")
                time.sleep(0.02)

    def measure(self, name: str) -> tuple[float, float]:
        """Voltage in V and current in A"""
        rail = self.rail(name)
        supply = self._power(rail)
        return supply.voltage(rail.channel), supply.current(rail.channel)

    def snapshot(self, frames: int = 60) -> dict[str, Any]:
        """What the bench sees now: supply and the last frames. Nothing is sent to the ECU, so that
        looking does not change what is there."""
        moment, supply = time.monotonic(), []
        for name in self.config.rails:
            try:
                voltage, current = self.measure(name)
                supply.append({"rail": name, "voltage": voltage, "current": current})
            except SmokeError as error:
                supply.append({"rail": name, "problem": str(error)})
        trace = [line for bus in self.buses.values() for line in bus.trace(moment, frames)]
        uds = self.project.uds
        names = {uds.request_id: "UDS request", uds.response_id: "UDS answer"} if uds else {}
        for line in trace:
            line["name"] = line["name"] or names.get(line["id"], "")
        trace.sort(key=lambda line: line["time"])
        found = {"supply": supply, "trace": trace[-frames:]}
        errors = {name: bus.errors_before(moment) for name, bus in self.buses.items()}
        return found | ({"errors": errors} if any(errors.values()) else {})

    def reconnect_debugger(self) -> None:
        """After a power cycle, if the bench has a debugger"""
        try:
            debugger = self.debugger
        except NotSetUp:
            return
        debugger.reconnect()

    def check(self) -> list[tuple[str, str, bool]]:
        """Connects each device on its own: name, what it says, and whether it works."""
        result = []
        if self.simulation:
            self.simulation.start()
        for device in self.devices.values():
            try:
                device.connect()
                result.append((device.name, device.identify(), True))
            except SmokeError as error:
                result.append((device.name, str(error), False))
            finally:
                try:
                    device.close()
                except Exception as error:
                    log.debug("closing %s: %s", device.name, error)
        for name, bus in self.config.buses.items():
            channel = CanChannel(name, bus, self.databases.get(name))
            try:
                channel.open()
                result.append((name, channel.identify(), True))
                channel.close()
            except SmokeError as error:
                result.append((name, str(error), False))
        if self.simulation:
            self.simulation.stop()
        return result
