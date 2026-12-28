"""TRACE32 through PYRCL, the Python remote API of Lauterbach.

TRACE32 has to be open, with these lines in its config file:

    RCL=NETTCP
    PORT=20000
"""

import time
from pathlib import Path

from ecu_smoke.drivers.base import Debugger, DeviceConfig, Value, driver
from ecu_smoke.errors import BenchError


class Trace32Config(DeviceConfig):
    host: str = "localhost"
    port: int = 20000
    timeout: float = 10.0
    startup: str | None = None  # PRACTICE script that selects the CPU and attaches
    attach: str = "SYStem.Attach"  # after a power cycle. TriCore can stay in StandBy: ""


@driver("trace32")
class Trace32(Debugger):
    Config = Trace32Config

    def connect(self) -> None:
        try:
            import lauterbach.trace32.rcl as rcl
        except ImportError as error:
            raise BenchError("TRACE32 needs: pip install ecu-smoke[trace32]") from error
        self._error = rcl.BaseError
        try:
            self._t32 = rcl.connect(
                node=self.config.host,
                port=self.config.port,
                protocol="TCP",
                timeout=self.config.timeout,
            )
        except (rcl.BaseError, OSError) as error:
            raise BenchError(
                f"TRACE32 does not answer on {self.config.host}:{self.config.port}. Is it open, "
                f"with RCL=NETTCP in its config file? ({error})"
            ) from error
        if self.config.startup:
            self.run_script(self.folder / self.config.startup, [], 60)

    def _do(self, what: str, action):
        try:
            return action()
        except (self._error, OSError) as error:
            raise BenchError(f"TRACE32: {what}: {error or type(error).__name__}") from error

    def identify(self) -> str:
        version = self._do("version", lambda: self._t32.fnc("VERSION.SOFTWARE()"))
        return f"TRACE32 {version}"

    def read(self, variable: str) -> Value:
        return self._do(f"read {variable}", lambda: self._t32.variable.read(variable).value)

    def write(self, variable: str, value: Value) -> None:
        self._do(f"write {variable}", lambda: self._t32.variable.write(variable, value))

    def is_running(self) -> bool:
        return bool(self._do("state", lambda: self._t32.fnc("STATE.RUN()")))

    def go(self) -> None:
        self._do("Go", self._t32.go)

    def halt(self) -> None:
        self._do("Break", self._t32.break_)

    def reconnect(self) -> None:
        if self.config.attach:
            self.command(self.config.attach)
        for _ in range(20):
            if self.is_running():
                return
            self.go()
            time.sleep(0.05)
        raise BenchError("TRACE32: the CPU does not run after the power cycle")

    def load_symbols(self, elf: Path) -> None:
        self.command(f'Data.LOAD.Elf "{elf}" /NoCODE /NoRegister')

    def run_script(self, script: Path, arguments: list[str], timeout: float) -> None:
        if not script.is_file():
            raise BenchError(f"TRACE32: there is no script {script}")
        text = " ".join([f'"{script}"', *(f'"{argument}"' for argument in arguments)])
        try:
            self._t32.cmm(text, timeout=timeout)
        except TimeoutError as error:
            raise BenchError(f"TRACE32: {script.name} did not end within {timeout:g} s") from error
        except (self._error, OSError) as error:
            raise BenchError(f"TRACE32: {script.name}: {error}") from error
        if self._do("error state", lambda: self._t32.fnc("ERROR.OCCURRED()")):
            message = self._do("error message", lambda: self._t32.fnc("ERROR.MESSAGE()"))
            raise BenchError(f"TRACE32: {script.name}: {message}")

    def command(self, text: str) -> None:
        self._do(text, lambda: self._t32.cmd(text))

    def close(self) -> None:
        if hasattr(self, "_t32"):
            self._do("disconnect", self._t32.disconnect)
