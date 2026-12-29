"""Messages of a bus, from DBC, ARXML, KCD or SYM."""

from pathlib import Path
from typing import Any, cast

import cantools
from cantools.database.can import Message

from ecu_smoke.can.protection import Error, Protector
from ecu_smoke.errors import CheckFailed, NotSetUp, SpecError
from ecu_smoke.spec.functions import Find
from ecu_smoke.spec.models import OwnProfile, Project, ProjectBus


def decode(message: Message, data: bytes, scaling: bool = True) -> dict[str, Any]:
    """Numbers and never the names of values, so that a test can calculate and compare"""
    return cast(dict[str, Any], message.decode(data, decode_choices=False, scaling=scaling))


class Database:
    def __init__(
        self,
        config: ProjectBus,
        path: Path,
        profiles: dict[str, OwnProfile] | None = None,
        find: Find = Path,
    ) -> None:
        """`profiles` are the protections of the project itself, and `find` knows their files."""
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
        self.protection = {
            name: Protector(self.message(name), protection, profiles, find)
            for name, protection in config.protection.items()
        }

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

    def can_be_wrong(self, message: str, error: Error | None) -> None:
        """Raises NotSetUp if the simulation cannot send this message with this error."""
        if error in (None, "length"):
            return
        protection = self.protection.get(message)
        reason = protection.cannot(error) if protection else f"{message} has no `protection`"
        if reason:
            raise NotSetUp(reason)

    def verify(self, message: Message, frames: list[bytes]) -> None:
        """Checks the protection of every frame, and that the counter goes up by one."""
        protection = self.protection.get(message.name)
        if not protection:
            raise SpecError(f"{message.name} has no protection in the project file")
        before = None
        for number, data in enumerate(frames, 1):
            if reason := protection.wrong(data):
                raise CheckFailed(f"{message.name}: {reason} in {data.hex(' ')}")
            counter = protection.counter_of(data)
            if protection.counter and before is not None and counter != protection.next(before):
                raise CheckFailed(
                    f"{message.name}: counter {counter} after {before} in frame {number}"
                )
            before = counter


def load_databases(project: Project) -> dict[str, Database]:
    return {
        name: Database(bus, project.path(bus.database), project.e2e_profiles, project.path)
        for name, bus in project.buses.items()
    }
