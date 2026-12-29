"""Power supplies with SCPI commands, over LAN, serial or USB.

The commands of a model are in a profile, so a new model needs a file and no code. Profiles of this
package are in `profiles/`. The bench file can also name an own file.
"""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from ecu_smoke.drivers.base import DeviceConfig, PowerSupply, driver
from ecu_smoke.errors import BenchError, SpecError

PROFILES = Path(__file__).parent / "profiles"


class ScpiProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    identity: str  # how the answer to *IDN? starts
    set_output: str
    set_protection: list[str] = []
    output_on: str
    output_off: str
    read_voltage: str
    read_current: str
    check_error: str = "SYST:ERR?"
    max_voltage: dict[int, float]  # of each channel


class ScpiConfig(DeviceConfig):
    profile: str
    address: str  # of VISA, for example TCPIP::192.168.10.20::INSTR
    baud: int | None = None  # only for a serial address, ASRL...
    timeout: float = 3.0


@driver("scpi-power")
class ScpiPower(PowerSupply):
    Config = ScpiConfig

    def __init__(self, *args, **kwargs) -> None:
        from ecu_smoke.spec.files import load

        super().__init__(*args, **kwargs)
        own = self.folder / self.config.profile
        file = own if own.is_file() else PROFILES / f"{self.config.profile}.yaml"
        self.profile = load(ScpiProfile, file)
        self._visa: Any = None  # pyvisa has no types

    def connect(self) -> None:
        import pyvisa

        self._failure = pyvisa.errors.Error, OSError
        try:
            self._visa = pyvisa.ResourceManager("@py").open_resource(
                self.config.address,
                read_termination="\n",
                write_termination="\n",
                timeout=self.config.timeout * 1000,
            )
            if self.config.baud:
                self._visa.baud_rate = self.config.baud
        except Exception as error:  # pyvisa-py raises a plain Exception, above all on Windows
            raise BenchError(f"{self.name} does not answer at {self.config.address}") from error
        found = self.identify()
        if not found.startswith(self.profile.identity):
            raise BenchError(f"{self.name}: expected {self.profile.identity}, but it is {found}")

    def _ask(self, command: str) -> str:
        try:
            return self._visa.query(command).strip()
        except self._failure as error:
            raise BenchError(f"{self.name}: no answer to {command}") from error

    def _do(self, command: str, **values) -> None:
        """A SCPI device does not say by itself that a command was wrong, so it is asked."""
        text = command.format(**values)
        try:
            self._visa.write(text)
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot send {text}") from error
        answer = self._ask(self.profile.check_error)
        if not answer.lstrip("+").startswith("0"):
            raise BenchError(f"{self.name}: {text}: {answer}")

    def _number(self, command: str, channel: int) -> float:
        answer = self._ask(command.format(channel=channel))
        try:
            return float(answer)
        except ValueError as error:
            raise BenchError(f"{self.name}: {answer!r} is not a number") from error

    def identify(self) -> str:
        return self._ask("*IDN?")

    def set_output(self, channel: int, voltage: float, current: float) -> None:
        most = self.profile.max_voltage.get(channel)
        if most is None:
            raise SpecError(f"{self.name}: {self.profile.model} has no channel {channel}")
        if not 0 <= voltage <= most:
            raise SpecError(f"{self.name}: channel {channel} gives at most {most:g} V")
        self._do(self.profile.set_output, channel=channel, voltage=voltage, current=current)

    def protect(self, channel: int, max_voltage: float) -> None:
        for command in self.profile.set_protection:
            self._do(command, channel=channel, max_voltage=max_voltage)

    def switch(self, channel: int, on: bool) -> None:
        self._do(self.profile.output_on if on else self.profile.output_off, channel=channel)

    def voltage(self, channel: int) -> float:
        return self._number(self.profile.read_voltage, channel)

    def current(self, channel: int) -> float:
        return self._number(self.profile.read_current, channel)

    def close(self) -> None:
        if self._visa:
            self._visa.close()
            self._visa = None
