"""Debugger of the simulated ECU. The other simulated devices use the real drivers."""

from pathlib import Path
from typing import Any

from ecu_smoke.drivers.base import Debugger, DeviceConfig, Value, driver
from ecu_smoke.errors import BenchError


class SimulatedDebuggerConfig(DeviceConfig):
    ecu: Any = None  # set by the simulation


@driver("simulated-debugger")
class SimulatedDebugger(Debugger):
    Config = SimulatedDebuggerConfig
    _halted = False

    def connect(self) -> None:
        if self.config.ecu is None:
            raise BenchError(f"{self.name} needs `simulation` in the bench file")

    def identify(self) -> str:
        return "Simulated debugger"

    def _variable(self, name: str) -> str:
        if name not in self.config.ecu.variables:
            raise BenchError(f"there is no variable {name}")
        return name

    def read(self, variable: str) -> Value:
        with self.config.ecu.lock:
            return self.config.ecu.variables[self._variable(variable)]

    def write(self, variable: str, value: Value) -> None:
        with self.config.ecu.lock:
            self.config.ecu.variables[self._variable(variable)] = value

    def is_running(self) -> bool:
        return self.config.ecu.running and not self._halted

    def go(self) -> None:
        self._halted = False

    def halt(self) -> None:
        self._halted = True

    def reconnect(self) -> None:
        self.go()

    def load_symbols(self, elf: Path) -> None:
        if not elf.is_file():
            raise BenchError(f"there is no file {elf}")

    def run_script(self, script: Path, arguments: list[str], timeout: float) -> None:
        if not script.is_file():
            raise BenchError(f"there is no script {script}")

    def command(self, text: str) -> None:
        pass

    def close(self) -> None:
        pass
