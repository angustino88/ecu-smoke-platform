"""The connection to a device with SCPI commands: over LAN, serial, USB or Telnet"""

import re
import socket
from typing import Any

from ecu_smoke.drivers.base import Device, DeviceConfig
from ecu_smoke.drivers.telnet import Telnet
from ecu_smoke.errors import BenchError


class ScpiConfig(DeviceConfig):
    address: str  # of VISA, for example TCPIP::192.168.10.20::INSTR, or telnet://host:port
    baud: int | None = None  # only for a serial address, ASRL...
    timeout: float = 3.0


class ScpiDevice(Device):
    """A driver says what the device must answer, and how to ask it for an error."""

    identity: str
    setup: list[str]
    check_error: str
    error_bits: int | None
    _visa: Any = None  # pyvisa has no types

    def probe(self) -> None:
        # After a lost answer, each question gets that of the one before. So look at what it says.
        found = self.identify()
        if self.identity.lower() not in found.lower():
            raise BenchError(f"{self.name}: expected {self.identity}, but it is {found}")

    def connect(self) -> None:
        self._failure: tuple[type[Exception], ...] = (OSError,)
        try:
            if place := re.fullmatch(r"telnet://([^:/]+):(\d+)/?", self.config.address):
                self._visa = Telnet(place[1], int(place[2]), self.config.timeout)
            else:
                self._visa = self._open()
        except Exception as error:  # pyvisa-py raises a plain Exception, above all on Windows
            raise BenchError(f"{self.name} does not answer at {self.config.address}") from error
        self.probe()
        for command in self.setup:
            self._do(command)

    def _open(self) -> Any:
        import pyvisa

        self._failure = pyvisa.errors.Error, OSError
        resource: Any = pyvisa.ResourceManager("@py").open_resource(
            self.config.address,
            read_termination="\n",
            write_termination="\n",
            timeout=self.config.timeout * 1000,
        )
        if self.config.baud:
            resource.baud_rate = self.config.baud
        if self.config.address.upper().endswith("::SOCKET"):
            # Otherwise each command waits about 40 ms for the one before. pyvisa-py has an
            # attribute for it, but cannot set it.
            session = resource.visalib.sessions[resource.session]
            session.interface.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return resource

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
        answer = self._ask(self.check_error)
        if self._is_error(answer):
            raise BenchError(f"{self.name}: {text}: {answer}")

    def _is_error(self, answer: str) -> bool:
        if self.error_bits is None:
            return not answer.lstrip("+").startswith("0")
        return not answer.lstrip("+").isdecimal() or bool(int(answer) & self.error_bits)

    def _number_of(self, command: str) -> float:
        answer = self._ask(command)
        try:
            return float(answer)
        except ValueError as error:
            raise BenchError(f"{self.name}: {answer!r} is not a number") from error

    def identify(self) -> str:
        return self._ask("*IDN?")

    def close(self) -> None:
        if self._visa:
            self._visa.close()
            self._visa = None
