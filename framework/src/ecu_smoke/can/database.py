"""Messages of a bus, from DBC, ARXML, KCD or SYM."""

from pathlib import Path
from typing import Any, cast

import cantools
from cantools.database.can import Message

from ecu_smoke.can.protection import PROFILES
from ecu_smoke.errors import CheckFailed, SpecError
from ecu_smoke.spec.models import ProjectBus, Protection


def decode(message: Message, data: bytes, scaling: bool = True) -> dict[str, Any]:
    """Numbers and never the names of values, so that a test can calculate and compare"""
    return cast(dict[str, Any], message.decode(data, decode_choices=False, scaling=scaling))


class Database:
    def __init__(self, config: ProjectBus, path: Path) -> None:
        self.config = config
        try:
            found = cantools.database.load_file(str(path))
        except FileNotFoundError as error:
            raise SpecError(f"{path}: this file does not exist") from error
        except Exception as error:  # cantools raises many types for a broken file
            raise SpecError(f"{path}: {error}") from error
        if not isinstance(found, cantools.database.can.Database):
            raise SpecError(f"{path}: this is not a database of a CAN bus")
        self._database = found
        if config.node not in {node.name for node in self._database.nodes}:
            names = ", ".join(node.name for node in self._database.nodes)
            raise SpecError(f"{path}: there is no node {config.node}. It has: {names}")
        for name, protection in config.protection.items():
            self._check(self.message(name), protection)

    def _check(self, message: Message, protection: Protection) -> None:
        if protection.profile not in PROFILES:
            raise SpecError(f"{message.name}: unknown protection {protection.profile}")
        self.signal(message.name, protection.counter)
        checksum = self.signal(message.name, protection.checksum)
        if checksum.length != 8 or _first_bit(checksum) % 8:
            raise SpecError(f"{message.name}: {checksum.name} must be one whole byte")

    def message(self, name: str) -> Message:
        try:
            return self._database.get_message_by_name(name)
        except KeyError as error:
            raise SpecError(f"there is no message {name} in the database") from error

    def signal(self, message: str, name: str):
        for signal in self.message(message).signals:
            if signal.name == name:
                return signal
        raise SpecError(f"message {message} has no signal {name}")

    def describe(self, can_id: int, data: bytes) -> tuple[str, dict[str, Any]]:
        """Name of a message and its signals. Empty if the database does not know it."""
        try:
            message = self._database.get_message_by_frame_id(can_id)
        except KeyError:
            return "", {}
        try:
            return message.name, decode(message, data)
        except Exception:  # a frame that is broken on purpose must not end the search for a cause
            return message.name, {}

    @property
    def sent(self) -> list[Message]:
        """By the ECU under test"""
        return [m for m in self._database.messages if self.config.node in m.senders]

    @property
    def received(self) -> list[Message]:
        return [
            m
            for m in self._database.messages
            if self.config.node not in m.senders
            and (self.config.node in m.receivers or m.name in self.config.network_management)
        ]

    def initial(self, message: Message) -> dict[str, Any]:
        raw = {s.name: s.raw_initial or 0 for s in message.signals}
        values = decode(message, message.encode(raw, scaling=False, strict=False))
        return values | self.config.initial.get(message.name, {})

    def protect(self, message: Message, data: bytes) -> bytes:
        """Writes the checksum into the encoded message."""
        protection = self.config.protection[message.name]
        place = _first_bit(self.signal(message.name, protection.checksum)) // 8
        result = bytearray(data)
        result[place] = PROFILES[protection.profile].checksum(
            protection.data_id, data[:place] + data[place + 1 :]
        )
        return bytes(result)

    def verify(self, message: Message, frames: list[bytes]) -> None:
        """Checks the checksum of every frame, and that the counter goes up by one."""
        protection = self.config.protection.get(message.name)
        if not protection:
            raise SpecError(f"{message.name} has no protection in the project file")
        top = PROFILES[protection.profile].counter_max
        before = None
        for number, data in enumerate(frames):
            if self.protect(message, data) != data:
                raise CheckFailed(f"{message.name}: wrong checksum in {data.hex(' ')}")
            counter = decode(message, data)[protection.counter]
            expected = None if before is None else (0 if before == top else before + 1)
            if expected is not None and counter != expected:
                raise CheckFailed(
                    f"{message.name}: counter {counter} after {before} in frame {number + 1}"
                )
            before = counter


def _first_bit(signal) -> int:
    return signal.start if signal.byte_order == "little_endian" else signal.start - 7
