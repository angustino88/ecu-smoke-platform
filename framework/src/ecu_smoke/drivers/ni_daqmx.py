"""Digital and analog lines of NI devices with the NI-DAQmx driver."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ecu_smoke.drivers.base import DeviceConfig, IoDevice, driver
from ecu_smoke.errors import BenchError, SpecError


class NiLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str  # Dev1/port0/line0, Dev1/ao0
    type: Literal["digital-output", "digital-input", "analog-output", "analog-input"]
    active_low: bool = False
    safe: float = 0.0  # of an analog output
    min: float = 0.0
    max: float = 5.0

    @model_validator(mode="after")
    def _range(self) -> NiLine:
        if not self.min <= self.safe <= self.max:
            raise ValueError("safe must be between min and max")
        return self


class NiConfig(DeviceConfig):
    lines: dict[str, NiLine]


@driver("ni-daqmx")
class NiDaqmx(IoDevice):
    Config = NiConfig

    @property
    def lines(self) -> set[str]:
        return set(self.config.lines)

    def connect(self) -> None:
        try:
            import nidaqmx
        except ImportError as error:
            raise BenchError("NI devices need: pip install ecu-smoke[ni]") from error
        self._tasks: dict[str, nidaqmx.Task] = {}
        self._failure = nidaqmx.errors.Error, OSError
        try:
            self._devices = [
                f"{device.product_type} {device.serial_num:X}"
                for device in nidaqmx.system.System.local().devices
            ]
            for name, line in self.config.lines.items():
                task = self._tasks[name] = nidaqmx.Task()
                if line.type == "digital-output":
                    task.do_channels.add_do_chan(line.channel)
                elif line.type == "digital-input":
                    task.di_channels.add_di_chan(line.channel)
                elif line.type == "analog-output":
                    task.ao_channels.add_ao_voltage_chan(
                        line.channel, min_val=line.min, max_val=line.max
                    )
                else:
                    task.ai_channels.add_ai_voltage_chan(
                        line.channel, min_val=line.min, max_val=line.max
                    )
        except self._failure as error:
            self.close()
            raise BenchError(f"{self.name}: {error}") from error

    def identify(self) -> str:
        return "NI: " + (", ".join(self._devices) or "no device")

    def set(self, line: str, value: bool | float) -> None:
        config = self.config.lines[line]
        if config.type == "digital-output":
            level: bool | float = bool(value) != config.active_low
        elif config.type == "analog-output":
            level = config.safe if value is False else float(value)
            if not config.min <= level <= config.max:
                raise SpecError(f"{line} must be between {config.min:g} and {config.max:g} V")
        else:
            raise SpecError(f"{line} is an input")
        try:
            self._tasks[line].write(level, auto_start=True)
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot set {line} ({error})") from error

    def get(self, line: str) -> bool | float:
        config = self.config.lines[line]
        try:
            value = self._tasks[line].read()
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot read {line} ({error})") from error
        return bool(value) != config.active_low if config.type.startswith("digital") else value

    def safe_state(self) -> None:
        for name, line in self.config.lines.items():
            if line.type.endswith("output"):
                self.set(name, False)

    def close(self) -> None:
        for task in getattr(self, "_tasks", {}).values():
            task.close()
        self._tasks = {}
