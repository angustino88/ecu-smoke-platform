"""What every device can do. Steps only know these classes, never a product.

A driver is a class with its settings (`Config`). The bench file uses its registered name:

    @driver("my-relay")
    class MyRelay(IoDevice): ...
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from importlib import import_module
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from ecu_smoke.errors import NotSetUp, SpecError

type Value = int | float
type Samples = dict[str, list[tuple[float, Value]]]  # variable: seconds since the start, value


class DeviceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    driver: str


class Device(ABC):
    Config: ClassVar[type[DeviceConfig]] = DeviceConfig
    kind: ClassVar[str]

    def __init__(self, name: str, config: DeviceConfig, folder: Path = Path(".")) -> None:
        self.name = name
        self.config: Any = config
        self.folder = folder  # of the bench file, for the files that it names

    @abstractmethod
    def connect(self) -> None:
        """Raises BenchError if the device is not there."""

    @abstractmethod
    def identify(self) -> str:
        """One line for `ecu-smoke check` and the report: product, version, serial number."""

    def safe_state(self) -> None:  # noqa: B027
        """Makes the device harmless. Called at the start, after a run and after an error."""

    @abstractmethod
    def close(self) -> None: ...

    def probe(self) -> None:
        """Raises BenchError if the connection is lost. Only between two tests."""
        self.identify()


class Debugger(Device):
    kind = "debugger"

    @abstractmethod
    def read(self, variable: str) -> Value: ...

    @abstractmethod
    def write(self, variable: str, value: Value) -> None: ...

    @abstractmethod
    def is_running(self) -> bool: ...

    @abstractmethod
    def go(self) -> None: ...

    @abstractmethod
    def halt(self) -> None: ...

    @abstractmethod
    def reconnect(self) -> None:
        """After the ECU was without power."""

    @abstractmethod
    def load_symbols(self, elf: Path) -> None: ...

    @abstractmethod
    def run_script(self, script: Path, arguments: list[str], timeout: float) -> None: ...

    @abstractmethod
    def command(self, text: str) -> None: ...

    def start_recording(self, variables: list[str], period: float) -> None:
        """Reads the variables again and again while other steps run."""
        raise NotSetUp(f"{self.name} cannot record variables")

    def stop_recording(self, keep: bool = True) -> Samples:
        """What was recorded. Empty without `keep`, or if there is no recording."""
        return {}


class PowerSupply(Device):
    kind = "power"

    @abstractmethod
    def set_output(self, channel: int, voltage: float, current: float) -> None: ...

    @abstractmethod
    def protect(self, channel: int, max_voltage: float) -> None: ...

    @abstractmethod
    def switch(self, channel: int, on: bool) -> None: ...

    @abstractmethod
    def voltage(self, channel: int) -> float: ...

    @abstractmethod
    def current(self, channel: int) -> float: ...


class IoDevice(Device):
    """Relays, digital and analog lines. The bench file gives each line a name."""

    kind = "io"

    @property
    @abstractmethod
    def lines(self) -> set[str]: ...

    @abstractmethod
    def set(self, line: str, value: bool | float) -> None:
        """True activates a line. False is its normal position."""

    def get(self, line: str) -> bool | float:
        raise SpecError(f"{self.name} cannot read {line}")

    def unit(self, line: str) -> str:
        """Of an analog line"""
        return ""

    def set_pwm(self, line: str, frequency: float, duty: float) -> None:
        """Hz and %. `set(line, False)` ends it."""
        raise SpecError(f"{self.name} cannot send a PWM signal on {line}")

    def get_pwm(self, line: str) -> tuple[float, float]:
        """Hz and %. Both are 0 if the line stands still: that is a result and not an error."""
        raise SpecError(f"{self.name} cannot measure a PWM signal on {line}")


def type_of(devices: dict[str, dict[str, Any]], line: str) -> str:
    """What the bench file says about a line: digital-input, pwm-output and so on. Empty: nothing"""
    for settings in devices.values():
        config = settings.get("lines", {}).get(line)
        if isinstance(config, dict):
            return str(config.get("type", ""))
    return ""


class RemoteHost(Device):
    kind = "remote"

    @abstractmethod
    def run(self, command: str, timeout: float) -> tuple[int, str]: ...

    @abstractmethod
    def upload(self, local: Path, remote: str) -> None: ...


_DRIVERS: dict[str, type[Device]] = {}
_OWN = ["trace32", "scpi_power", "scpi_io", "serial_relay", "ni_daqmx", "ssh"]


def driver[T: type[Device]](name: str) -> Callable[[T], T]:
    def register(cls: T) -> T:
        if _DRIVERS.get(name, cls).__qualname__ != cls.__qualname__:
            raise SpecError(f"there are two drivers with the name {name}")
        _DRIVERS[name] = cls
        return cls

    return register


def drivers() -> dict[str, type[Device]]:
    for module in _OWN:
        import_module(f"ecu_smoke.drivers.{module}")
    import_module("ecu_smoke.simulation.devices")
    for entry in entry_points(group="ecu_smoke.drivers"):
        entry.load()
    return _DRIVERS


def create(name: str, settings: dict[str, Any], folder: Path) -> Device:
    from ecu_smoke.spec.files import problems

    known = drivers()
    cls = known.get(settings.get("driver", ""))
    if not cls:
        raise SpecError(f"device {name}: driver must be one of {', '.join(sorted(known))}")
    try:
        return cls(name, cls.Config.model_validate(settings), folder)
    except ValidationError as error:
        raise SpecError(f"device {name}: {problems(error)}") from error
