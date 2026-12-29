"""Debugger of the simulated ECU. The other simulated devices use the real drivers."""

import threading
import time
from pathlib import Path
from typing import Any

from ecu_smoke.drivers.base import Debugger, DeviceConfig, Samples, Value, driver
from ecu_smoke.errors import BenchError, SpecError


class SimulatedDebuggerConfig(DeviceConfig):
    ecu: Any = None  # set by the simulation


@driver("simulated-debugger")
class SimulatedDebugger(Debugger):
    Config = SimulatedDebuggerConfig
    _halted = False
    _recorder: threading.Thread | None = None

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

    def start_recording(self, variables: list[str], period: float) -> None:
        if self._recorder:
            raise SpecError("the debugger is still recording")
        if not self.is_running():
            raise BenchError("the CPU stands still, so there is nothing to record")
        self._samples: Samples = {self._variable(v): [] for v in variables}
        self._end = threading.Event()
        self._recorder = threading.Thread(target=self._record, args=(period,), daemon=True)
        self._recorder.start()

    def _record(self, period: float) -> None:
        start = time.monotonic()
        while not self._end.is_set():
            with self.config.ecu.lock:
                if self.is_running():
                    now = time.monotonic() - start
                    for name, samples in self._samples.items():
                        samples.append((now, self.config.ecu.variables[name]))
            self._end.wait(period)

    def stop_recording(self, keep: bool = True) -> Samples:
        if not self._recorder:
            return {}
        self._end.set()
        self._recorder.join()
        self._recorder = None
        return self._samples if keep else {}

    def close(self) -> None:
        self.stop_recording(keep=False)
