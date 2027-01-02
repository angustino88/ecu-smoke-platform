"""Measuring devices, electronic loads and generators with SCPI commands.

The bench file gives each line its commands, so a new device needs no code:

    meter:
      driver: scpi-io
      address: TCPIP::192.168.10.30::INSTR
      identity: "34465A"
      lines:
        LAMP_CURRENT: {read: "MEAS:CURR:DC?", unit: A}
    load:
      driver: scpi-io
      address: TCPIP::192.168.10.31::INSTR
      identity: IT8512
      lines:
        MOTOR_LOAD: {set: "CURR {value}", activate: "INP ON", release: "INP OFF", max: 5, unit: A}
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ecu_smoke.drivers.base import IoDevice, driver
from ecu_smoke.drivers.scpi import ScpiConfig, ScpiDevice
from ecu_smoke.errors import SpecError


class ScpiLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    read: str | None = None  # a question whose answer is one number
    set: str | None = None  # with {value}
    activate: str | None = None  # sent after `set`
    release: str | None = None  # its harmless position
    min: float = 0.0
    max: float | None = None
    factor: float = 1.0  # of what the device says, for a shunt or a current clamp
    unit: str = ""

    @model_validator(mode="after")
    def _complete(self) -> ScpiLine:
        output = self.set or self.activate
        if not (self.read or output):
            raise ValueError("needs read, set or activate")
        if output and not self.release:
            raise ValueError("needs release, so that the end of a test can make it harmless")
        if self.set and ("{value}" not in self.set or self.max is None):
            raise ValueError("set needs {value} in its command, and max")
        return self


class ScpiIoConfig(ScpiConfig):
    identity: str = Field(min_length=1)  # a part of the answer to *IDN?
    setup: list[str] = []  # once after connecting
    check_error: str = "SYST:ERR?"
    error_bits: int | None = None  # if the answer is a number with one bit per error: *ESR?
    lines: dict[str, ScpiLine]


@driver("scpi-io")
class ScpiIo(ScpiDevice, IoDevice):
    Config = ScpiIoConfig

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.identity, self.setup = self.config.identity, self.config.setup
        self.check_error, self.error_bits = self.config.check_error, self.config.error_bits

    @property
    def lines(self) -> set[str]:
        return set(self.config.lines)

    def unit(self, line: str) -> str:
        return self.config.lines[line].unit

    def set(self, line: str, value: bool | float) -> None:
        config = self.config.lines[line]
        if value is False:
            command = config.release
        elif value is True:
            command = config.activate
        else:
            if not config.set:
                raise SpecError(f"{line} can only be switched on and off")
            if not config.min <= value <= config.max:
                limits = f"{config.min:g} and {config.max:g} {config.unit}".rstrip()
                raise SpecError(f"{line} must be between {limits}")
            # Without an exponent, which not every device understands
            self._do(config.set, value=f"{value / config.factor:.6f}".rstrip("0").rstrip("."))
            if config.activate:
                self._do(config.activate)
            return
        if not command:
            raise SpecError(f"{line} is an input" if config.read else f"{line} needs a value")
        self._do(command)

    def get(self, line: str) -> bool | float:
        config = self.config.lines[line]
        if not config.read:
            raise SpecError(f"{line} is an output")
        return self._number_of(config.read) * config.factor

    def safe_state(self) -> None:
        for name, line in self.config.lines.items():
            if line.release:
                self.set(name, False)
