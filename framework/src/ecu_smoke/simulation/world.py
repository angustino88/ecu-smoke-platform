"""Connects the simulated ECU with the simulated devices of the bench.

The power supply and the relay module are small servers on this PC, so the real drivers talk to them
with their real commands.
"""

import socketserver
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ecu_smoke.errors import SpecError
from ecu_smoke.simulation.config import EcuConfig
from ecu_smoke.simulation.ecu import SimulatedEcu
from ecu_smoke.spec.files import load
from ecu_smoke.spec.models import BenchConfig

DEMO = Path(__file__).parent / "demo"


class _Server:
    """A TCP server for one device"""

    def __init__(self, handle: Callable[[Any], None]) -> None:
        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                try:
                    handle(self)
                except OSError:
                    pass  # the client has gone

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class Simulation:
    """`devices` are the settings from the bench file. Those with the address or the port
    `simulated` get the place of a simulated device."""

    def __init__(self, config: BenchConfig, devices: dict[str, dict[str, Any]]) -> None:
        demo = config.simulation in (None, "demo")
        file = DEMO / "ecu.yaml" if demo else config.folder / str(config.simulation)
        ecu = load(EcuConfig, file)
        if ecu.bus not in config.buses:
            raise SpecError(f"the simulated ECU needs a bus {ecu.bus} in the bench file")
        bus = config.buses[ecu.bus]
        if bus.interface != "virtual":
            raise SpecError("a simulated ECU needs the CAN interface `virtual`")
        self.ecu = SimulatedEcu(ecu, file.parent, str(bus.channel))
        self._servers: list[_Server] = []
        self._rails = {(r.device, r.channel): name for name, r in config.rails.items()}
        for name, settings in devices.items():
            if settings.get("address") == "simulated":
                port = self._serve(self._supply(name))
                settings["address"] = f"TCPIP::127.0.0.1::{port}::SOCKET"
            elif settings.get("port") == "simulated":
                port = self._serve(self._relay(settings["lines"]))
                settings["port"] = f"socket://127.0.0.1:{port}"
            elif settings.get("driver") == "simulated-debugger":
                settings["ecu"] = self.ecu

    def _serve(self, handle: Callable[[Any], None]) -> int:
        self._servers.append(_Server(handle))
        return self._servers[-1].port

    def start(self) -> None:
        self.ecu.start()

    def stop(self) -> None:
        self.ecu.stop()
        for server in self._servers:
            server.stop()

    def set_line(self, line: str, active: bool) -> None:
        wiring = self.ecu.config.wiring
        with self.ecu.lock:
            if line == wiring.short_line:
                self.ecu.shorted = active
            elif line == wiring.wake_line:
                self.ecu.wake_line = active
            elif line in self.ecu.variables:
                self.ecu.variables[line] = float(active)

    # ---- Devices

    def _supply(self, device: str) -> Callable[[Any], None]:
        """Understands the commands of the Rigol DP832 that its profile uses."""
        import re

        set_to, on = {1: 0.0, 2: 0.0, 3: 0.0}, {1: False, 2: False, 3: False}
        errors: list[str] = []

        def update() -> None:
            for channel in set_to:
                if self._rails.get((device, channel)) == self.ecu.config.wiring.supply_rail:
                    with self.ecu.lock:
                        self.ecu.voltage = set_to[channel] if on[channel] else 0.0

        def answer(command: str) -> str | None:
            if command == "*IDN?":
                return "RIGOL TECHNOLOGIES,DP832,SIMULATED,00.01"
            if match := re.fullmatch(r":OUTP\? CH([123])", command):
                return "ON" if on[int(match[1])] else "OFF"
            if command == ":SYST:ERR?":
                return errors.pop(0) if errors else '0,"No error"'
            if match := re.fullmatch(r":APPL CH([123]),([\d.]+),([\d.]+)", command):
                set_to[int(match[1])] = float(match[2])
            elif match := re.fullmatch(r":OUTP CH([123]),(ON|OFF)", command):
                on[int(match[1])] = match[2] == "ON"
            elif match := re.fullmatch(r":MEAS:(VOLT|CURR)\? CH([123])", command):
                channel = int(match[2])
                if match[1] == "VOLT":
                    return f"{set_to[channel] if on[channel] else 0:.3f}"
                main = self._rails.get((device, channel)) == self.ecu.config.wiring.supply_rail
                return f"{self.ecu.current if main else 0.0:.4f}"
            elif not re.fullmatch(r":OUTP:OVP(:VAL CH[123],[\d.]+| CH[123],ON)", command):
                errors.append('-113,"Undefined header; keyword cannot be found"')
            update()
            return None

        def handle(connection) -> None:
            for line in connection.rfile:
                reply = answer(line.decode().strip())
                if reply is not None:
                    connection.wfile.write(reply.encode() + b"\n")

        return handle

    def _relay(self, lines: dict[str, Any]) -> Callable[[Any], None]:
        """Understands the bytes that the bench file gives to each line."""
        known = {}
        for name, line in lines.items():
            known[bytes.fromhex(line["activate"])] = (name, True)
            known[bytes.fromhex(line["release"])] = (name, False)
        size = max(len(k) for k in known)

        def handle(connection) -> None:
            received = b""
            while chunk := connection.request.recv(64):
                received += chunk
                for command, (name, active) in known.items():
                    while command in received:
                        received = received.replace(command, b"", 1)
                        self.set_line(name, active)
                received = received[-size:]

        return handle
