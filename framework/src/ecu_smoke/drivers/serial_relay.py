"""Relay modules on a COM port. The bench file has the bytes for each line."""

from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from ecu_smoke.drivers.base import DeviceConfig, IoDevice, driver
from ecu_smoke.errors import BenchError
from ecu_smoke.spec.types import HexBytes


class RelayLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    activate: HexBytes
    release: HexBytes


class RelayConfig(DeviceConfig):
    port: str | None = None  # COM5, or an address of pySerial such as socket://host:port
    usb_serial: str | None = None  # better: it stays the same in another USB port
    baud: int = 9600
    lines: dict[str, RelayLine]

    @model_validator(mode="after")
    def _place(self) -> RelayConfig:
        if bool(self.port) == bool(self.usb_serial):
            raise ValueError("needs either port or usb_serial")
        return self


@driver("serial-relay")
class SerialRelay(IoDevice):
    Config = RelayConfig
    _serial: Any = None  # not open yet

    @property
    def lines(self) -> set[str]:
        return set(self.config.lines)

    def _port(self) -> str:
        from serial.tools import list_ports

        if self.config.port:
            return self.config.port
        found = list(list_ports.comports())
        for port in found:
            if port.serial_number == self.config.usb_serial:
                return port.device
        there = ", ".join(f"{p.device} ({p.serial_number})" for p in found) or "none"
        raise BenchError(f"{self.name}: no USB adapter {self.config.usb_serial}. Found: {there}")

    def connect(self) -> None:
        import serial

        self._failure = serial.SerialException, OSError
        port = self._port()
        try:
            self._serial = serial.serial_for_url(
                port, baudrate=self.config.baud, timeout=1, write_timeout=1, do_not_open=True
            )
            # Some modules restart when a program sets these two while it opens the port.
            self._serial.dtr = self._serial.rts = False
            self._serial.open()
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot open {port} ({error})") from error

    def identify(self) -> str:
        return f"Relay module on {self._serial.port}, {len(self.lines)} lines"

    def probe(self) -> None:
        """Most modules never answer, but the port says whether its USB adapter is still there."""
        try:
            self._serial.in_waiting  # noqa: B018
        except self._failure as error:
            raise BenchError(f"{self.name}: its port is gone ({error})") from error

    def set(self, line: str, value: bool | float) -> None:
        config = self.config.lines[line]
        try:
            self._serial.write(config.activate if value else config.release)
            self._serial.flush()
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot switch {line} ({error})") from error

    def safe_state(self) -> None:
        for line in self.config.lines:
            self.set(line, False)

    def close(self) -> None:
        if self._serial:
            self._serial.close()
            self._serial = None
