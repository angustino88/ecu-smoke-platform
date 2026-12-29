"""TRACE32 through PYRCL, the Python remote API of Lauterbach.

TRACE32 has to be open, with these lines in its config file:

    RCL=NETTCP
    PORT=20000

With `RCL=NETASSIST` it talks UDP, and the bench file needs `protocol: UDP`.
"""

import math
import tempfile
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from ecu_smoke.drivers.base import Debugger, DeviceConfig, Samples, Value, driver
from ecu_smoke.drivers.snooper import address_of, read_list
from ecu_smoke.errors import BenchError, SpecError

LONGEST_RECORDING = 600.0  # s. The memory for it is reserved at the start
# Decimal numbers in the columns that `snooper.read_list` understands, without a cut
LIST = [
    "PRinTer.FileType CSV",
    "WinTABS 1000. 1000. 1000. 1000.",
    "SETUP.Var %Decimal.on %Hex.off %BINary.off %Ascii.off %DUMP.off %INheritedName.off",
    "WinPrint.SNOOPer.List Address Data TIme.Back Mark Var",
]


class Trace32Config(DeviceConfig):
    host: str = "localhost"
    port: int = 20000
    protocol: Literal["TCP", "UDP"] = "TCP"  # UDP for RCL=NETASSIST
    packlen: int = Field(1024, ge=256, le=16384)  # only for UDP: PACKLEN of the config file
    timeout: float = 10.0
    startup: str | None = None  # PRACTICE script that selects the CPU and attaches
    attach: str = "SYStem.Attach"  # after a power cycle. TriCore can stay in StandBy: ""


@driver("trace32")
class Trace32(Debugger):
    Config = Trace32Config
    _recorded: dict[int, str] | None = None  # address and name, while a recording goes on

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
                protocol=self.config.protocol,
                packlen=self.config.packlen,
                timeout=self.config.timeout,
            )
        except (rcl.BaseError, OSError) as error:
            rcl_line = "NETTCP" if self.config.protocol == "TCP" else "NETASSIST"
            raise BenchError(
                f"TRACE32 does not answer on {self.config.host}:{self.config.port}. Is it open, "
                f"with RCL={rcl_line} in its config file? ({error})"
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
        value = self._do(f"read {variable}", lambda: self._t32.variable.read(variable).value)
        if isinstance(value, bool):
            return int(value)
        if not isinstance(value, int | float):
            raise BenchError(f"TRACE32: {variable} is not a number: {value!r}")
        return value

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

    # ---- Recording, with the SNOOPer trace

    def start_recording(self, variables: list[str], period: float) -> None:
        if self._recorded is not None:
            raise SpecError("TRACE32 is still recording")
        if not self.is_running():
            raise BenchError("TRACE32: the CPU stands still, so there is nothing to record")
        addresses: dict[int, str] = {}
        for variable in variables:
            place = self._do(variable, lambda v=variable: self._t32.fnc(f"Var.ADDRESS({v})"))
            address = address_of(str(place))
            if address in addresses:  # the list only has the address
                raise SpecError(f"{variable} and {addresses[address]} have the same address")
            addresses[address] = variable
        self._recorded = addresses
        records = math.ceil(LONGEST_RECORDING / period) * len(variables)
        for command in (
            "SNOOPer.RESet",
            "SNOOPer.Mode Memory",
            "SNOOPer.Mode Stack",  # keeps the beginning. FIFO would lose it without a word
            "SNOOPer.Mode Changes OFF",
            "SNOOPer.Mode SLAVE ON",  # only while the CPU runs
            "SNOOPer.Mode StopAndGo OFF",  # never stops the ECU to read
            f"SNOOPer.SIZE {records}.",
            f"SNOOPer.Rate {period * 1000:g}ms",
            "SNOOPer.AutoArm ON",  # goes on after a power cycle
            "SNOOPer.AutoInit OFF",
            "SNOOPer.SELect " + " ".join(f"V.RANGE({v})" for v in variables),
            "SNOOPer.Init",
            "SNOOPer.Arm",
        ):
            self.command(command)

    def stop_recording(self, keep: bool = True) -> Samples:
        if self._recorded is None:
            return {}
        addresses, self._recorded = self._recorded, None
        self.command("SNOOPer.OFF")
        try:
            return self._samples(addresses) if keep else {}
        finally:
            self.command("SNOOPer.RESet")  # or it would record again at the next Go

    def _samples(self, addresses: dict[int, str]) -> Samples:
        number = self._do("records", lambda: self._t32.fnc("SNOOPer.RECORDS()"))
        size = self._do("size", lambda: self._t32.fnc("SNOOPer.SIZE()"))
        if not number:
            raise BenchError("TRACE32 has recorded nothing. Can it read while the CPU runs?")
        if number >= size:
            raise BenchError(f"TRACE32: the recording was longer than {LONGEST_RECORDING:g} s")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            file = Path(folder, "recording.csv")
            self.command(f'PRinTer.FILE "{file}"')
            for command in LIST:
                self.command(command)
            return read_list(self._printed(file), addresses, number)

    def _printed(self, file: Path) -> str:
        """The text of the file as soon as TRACE32 does not write to it any more."""
        end, before = time.monotonic() + self.config.timeout, -1
        while time.monotonic() < end:
            size = file.stat().st_size if file.is_file() else 0
            if size and size == before:
                return file.read_text(encoding="utf-8", errors="replace")
            before = size
            time.sleep(0.1)
        raise BenchError(f"TRACE32 did not write {file}. It has to run on this PC for a recording")

    def close(self) -> None:
        if hasattr(self, "_t32"):
            self._do("disconnect", self._t32.disconnect)
