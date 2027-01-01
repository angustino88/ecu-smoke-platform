"""Digital, analog and PWM lines of NI devices with the NI-DAQmx driver.

PWM needs a device with counters that can do it, such as USB-6210 or USB-6341. A USB-6001 cannot.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ecu_smoke.drivers.base import DeviceConfig, IoDevice, driver
from ecu_smoke.errors import BenchError, SpecError

NO_EDGES = -200284  # "some or all of the samples requested have not yet been acquired"


class NiLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: str  # Dev1/port0/line0, Dev1/ao0, Dev1/ctr0
    type: Literal[
        "digital-output", "digital-input", "analog-output", "analog-input", "pwm-output",
        "pwm-input",
    ]  # fmt: skip
    active_low: bool = False
    safe: float = 0.0  # of an analog output, in V
    min: float = 0.0  # V at the device
    max: float = 5.0
    factor: float = 1.0  # value = volts * factor + offset, for a divider, a shunt or a sensor
    offset: float = 0.0
    unit: str = "V"
    min_frequency: float = 10.0  # Hz, of a PWM input. The device measures more exactly inside of it
    max_frequency: float = 20_000.0

    @model_validator(mode="after")
    def _range(self) -> NiLine:
        if not self.min <= self.safe <= self.max:
            raise ValueError("safe must be between min and max")
        if self.factor == 0:
            raise ValueError("factor cannot be 0")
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
        self._library = nidaqmx
        self._tasks: dict[str, nidaqmx.Task] = {}
        self._failure = nidaqmx.errors.Error, OSError
        try:
            self._devices = [
                f"{device.product_type} {device.serial_num:X}"
                for device in nidaqmx.system.System.local().devices
            ]
            for name, line in self.config.lines.items():
                if line.type.startswith("pwm"):
                    continue  # its task exists only while it is used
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
            level = config.safe
            if value is not False:
                level = (float(value) - config.offset) / config.factor
            if not config.min <= level <= config.max:
                ends = sorted(x * config.factor + config.offset for x in (config.min, config.max))
                raise SpecError(f"{line} must be between {ends[0]:g} and {ends[1]:g} {config.unit}")
        elif config.type == "pwm-output" and value is False:
            return self._end(line)
        elif config.type == "pwm-output":
            raise SpecError(f"{line} needs a frequency and a duty cycle")
        else:
            raise SpecError(f"{line} is an input")
        try:
            self._tasks[line].write(level, auto_start=True)
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot set {line} ({error})") from error

    def _end(self, line: str) -> None:
        if task := self._tasks.pop(line, None):
            try:
                task.close()
            except self._failure as error:
                raise BenchError(f"{self.name}: cannot end {line} ({error})") from error

    def unit(self, line: str) -> str:
        config = self.config.lines[line]
        kind = config.type.partition("-")[0]
        return {"analog": config.unit, "pwm": "Hz"}.get(kind, "")

    def set_pwm(self, line: str, frequency: float, duty: float) -> None:
        config = self.config.lines[line]
        if config.type != "pwm-output":
            raise SpecError(f"{line} is not a pwm-output")
        self._end(line)
        part = (100 - duty if config.active_low else duty) / 100
        mode = self._library.constants.AcquisitionType.CONTINUOUS
        try:
            task = self._tasks[line] = self._library.Task()
            task.co_channels.add_co_pulse_chan_freq(config.channel, freq=frequency, duty_cycle=part)
            task.timing.cfg_implicit_timing(sample_mode=mode)
            task.start()
        except self._failure as error:
            self._end(line)
            raise BenchError(f"{self.name}: cannot send on {line} ({error})") from error

    def get_pwm(self, line: str) -> tuple[float, float]:
        config = self.config.lines[line]
        if config.type != "pwm-input":
            raise SpecError(f"{line} is not a pwm-input")
        try:
            with self._library.Task() as task:
                task.ci_channels.add_ci_pulse_chan_freq(
                    config.channel, min_val=config.min_frequency, max_val=config.max_frequency
                )
                found = task.read(timeout=max(0.2, 5 / config.min_frequency))
        except self._failure as error:
            if getattr(error, "error_code", 0) == NO_EDGES:
                return 0.0, 0.0
            raise BenchError(f"{self.name}: cannot measure {line} ({error})") from error
        duty = found.duty_cycle * 100
        return found.freq, 100 - duty if config.active_low else duty

    def get(self, line: str) -> bool | float:
        config = self.config.lines[line]
        if config.type == "pwm-input":
            return self.get_pwm(line)[0]
        if config.type == "pwm-output":
            raise SpecError(f"{line} is an output")
        try:
            value = self._tasks[line].read()
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot read {line} ({error})") from error
        if config.type.startswith("digital"):
            return bool(value) != config.active_low
        return value * config.factor + config.offset

    def safe_state(self) -> None:
        for name, line in self.config.lines.items():
            if line.type.endswith("output"):
                self.set(name, False)

    def close(self) -> None:
        for task in getattr(self, "_tasks", {}).values():
            task.close()
        self._tasks = {}
