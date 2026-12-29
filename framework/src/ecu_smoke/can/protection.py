"""End-to-end protection: counter, checksum and data ID in messages.

The profiles of AUTOSAR are from the "E2E Protocol Specification" (document 849, R25-11). The tests
have all of its examples. docs/e2e.md shows how a project uses them, and how it describes the
protection of a manufacturer.
"""

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Literal, NamedTuple

from cantools.database.can import Message, Signal

from ecu_smoke.can.crc import CRC8_H2F, CRC8_P01, CRC16, CRC32_J1939, CRC32_P4, CRC64, Crc
from ecu_smoke.can.formula import Formula, Value
from ecu_smoke.errors import SpecError
from ecu_smoke.spec.models import OwnProfile, Protection

# Not a `type`, so that the form of the web page gets the list itself
Error = Literal["checksum", "counter", "counter_jump", "data_id", "length", "length_field"]
"""What the simulation can do wrong on purpose. `counter`: it stands still."""


# ---- Where something is in a message


class Place(NamedTuple):
    """Bits of a field, the least significant one first. Bit 10 is bit 2 of byte 1."""

    bits: tuple[int, ...]

    @classmethod
    def at(cls, first: int, length: int, big_endian: bool = False) -> Place:
        if not big_endian or length <= 8:
            return cls(tuple(range(first, first + length)))
        whole = range(length // 8 - 1, -1, -1)
        return cls(tuple(first + 8 * byte + bit for byte in whole for bit in range(8)))

    @classmethod
    def of(cls, signal: Signal) -> Place:
        if signal.byte_order == "little_endian":
            return cls.at(signal.start, signal.length)
        bits = [signal.start]  # the most significant one
        while len(bits) < signal.length:
            bits.append(bits[-1] - 1 if bits[-1] % 8 else bits[-1] + 15)
        return cls(tuple(reversed(bits)))

    @property
    def touches(self) -> list[int]:
        """The bytes in which it is"""
        return sorted({bit // 8 for bit in self.bits})

    @property
    def whole(self) -> bool:
        """Whether it fills its bytes"""
        return len(self.bits) == 8 * len(self.touches)

    @property
    def highest(self) -> int:
        return (1 << len(self.bits)) - 1

    def read(self, data: bytes | bytearray) -> int:
        return sum((data[b // 8] >> b % 8 & 1) << n for n, b in enumerate(self.bits))

    def write(self, data: bytearray, value: int) -> None:
        for n, bit in enumerate(self.bits):
            mask = 1 << bit % 8
            data[bit // 8] = data[bit // 8] & ~mask | (mask if value >> n & 1 else 0)

    def __str__(self) -> str:
        first, last = self.touches[0], self.touches[-1]
        if not self.whole:
            low = min(self.bits)
            return f"byte {first}, {len(self.bits)} bits from bit {low % 8}"
        return f"byte {first}" if first == last else f"bytes {first} to {last}"


# ---- The profiles of AUTOSAR


@dataclass(frozen=True)
class Autosar:
    """All places are bits from the beginning of the header: the first one and their number."""

    about: str
    crc: Crc
    size: int  # of the header in bytes
    checksum: tuple[int, int]
    counter: tuple[int, int]
    highest: int  # value of the counter
    big_endian: bool = True
    length: tuple[int, int] | None = None
    data_id: tuple[int, int] | None = None  # when it is in the message
    message: bool = False  # message type, message result and source ID follow behind
    id_bits: int = 32  # 0: the profile has no data ID
    modes: tuple[str, ...] = ()  # how the data ID can be used, see `data_id_mode`
    list: bool = False  # one data ID for each value of the counter
    behind: Literal["little", "big"] | None = None  # the data ID follows the data in the checksum
    only_payload: bool = False  # the counter is not in the checksum
    shortest: int = 0  # protected bytes
    longest: int = 4096

    def content(self, data: bytes, ids: tuple[int, ...], counter: int, mode: str) -> bytes:
        """What the checksum is calculated from. `data` does not have the checksum."""
        if self.list:
            return data + bytes([ids[counter]])
        if self.behind:
            return data + ids[0].to_bytes(2, self.behind)
        if self.modes:
            low, high = ids[0] & 0xFF, ids[0] >> 8
            before = {
                "both": [low, high],
                "alternating": [high if counter % 2 else low],
                "low": [low],
                "nibble": [low, 0],
            }
            return bytes(before[mode]) + data
        return data[self.size - self.crc.width // 8 :] if self.only_payload else data


def _p01(about: str, modes: tuple[str, ...]) -> Autosar:
    return Autosar(
        about, CRC8_P01, 2, (0, 8), (8, 4), 14, False, id_bits=16, modes=modes, longest=32
    )


def _p02(about: str) -> Autosar:
    return Autosar(about, CRC8_H2F, 2, (0, 8), (8, 4), 15, False, id_bits=8, list=True, longest=32)


def _p04(about: str, message: bool = False, longest: int = 4096) -> Autosar:
    return Autosar(
        about, CRC32_P4, 16 if message else 12, (64, 32), (16, 16), 0xFFFF,
        length=(0, 16), data_id=(32, 32), message=message, longest=longest,
    )  # fmt: skip


def _long(about: str, crc: Crc, message: bool = False) -> Autosar:
    """Profiles 7 and 8: the checksum, and then three fields with 32 bits"""
    n, more = crc.width, 32 if message else 0
    return Autosar(
        about, crc, (n + 96 + more) // 8, (0, n), (n + 32, 32), 0xFFFFFFFF,
        length=(n, 32), data_id=(n + 64, 32), message=message, longest=1 << 22,
    )  # fmt: skip


_METHOD = "with message type, message result and source ID"
AUTOSAR = {
    "e2e-p01": _p01(
        "CRC-8 0x1D, counter 0 to 14. All ways to use the data ID",
        ("both", "alternating", "low", "nibble"),
    ),
    "e2e-p02": _p02("CRC-8 0x2F, counter 0 to 15, 16 data IDs"),
    "e2e-p04": _p04("CRC-32 0xF4ACFB13, counter with 16 bits, length and data ID in the message"),
    "e2e-p05": Autosar(
        "CRC-16 0x1021, counter with 8 bits", CRC16, 3, (0, 16), (16, 8), 0xFF, False,
        id_bits=16, behind="little",
    ),
    "e2e-p06": Autosar(
        "CRC-16 0x1021, counter with 8 bits, length in the message", CRC16, 5, (0, 16), (32, 8),
        0xFF, length=(16, 16), id_bits=16, behind="big",
    ),
    "e2e-p07": _long("CRC-64, counter with 32 bits, length and data ID in the message", CRC64),
    "e2e-p08": _long(
        "CRC-32 0xF4ACFB13, counter with 32 bits, length and data ID in the message", CRC32_P4
    ),
    "e2e-p11": _p01("As profile 1, data ID `both` or `nibble`", ("both", "nibble")),
    "e2e-p22": _p02("As profile 2"),
    "e2e-p44": _p04("As profile 4, for longer data", longest=65535),
    # Here the specification does not agree with itself. Its text has the counter in the checksum
    # and the lowest byte first, its two examples have neither. J1939-76 decides: only the payload
    # (CAN Newsletter 1/2024, page 4), lowest byte first (AUTOSAR document 1106, chapter 7).
    "e2e-p76": Autosar(
        "SAE J1939-76: CRC-32 0x6938392D over the payload, counter with 5 bits, no data ID",
        CRC32_J1939, 5, (8, 32), (0, 5), 31, False, id_bits=0, only_payload=True,
        shortest=6, longest=13,
    ),
    "e2e-p04m": _p04(f"Profile 4 {_METHOD}", message=True),
    "e2e-p07m": _long(f"Profile 7 {_METHOD}", CRC64, message=True),
    "e2e-p08m": _long(f"Profile 8 {_METHOD}", CRC32_P4, message=True),
    "e2e-p44m": _p04(f"Profile 44 {_METHOD}", message=True, longest=65535),
}  # fmt: skip

# Usual checksums without a data ID. A project describes others in `e2e_profiles`.
STANDARD = {
    name: OwnProfile.model_validate({"about": about, "formula": formula})
    for name, about, formula in (
        ("crc8-j1850", "CRC-8 SAE J1850", "crc8(0x1D, 0xFF, 0xFF, data)"),
        ("crc8-07", "CRC-8 0x07", "crc8(0x07, 0, 0, data)"),
        ("crc16-ccitt", "CRC-16 CCITT", "crc16(0x1021, 0xFFFF, 0, data)"),
        ("crc32-ethernet", "CRC-32", "crc32r(0x04C11DB7, 0xFFFFFFFF, 0xFFFFFFFF, data)"),
        ("sum", "All other bytes added", "sum(data)"),
        ("inverted-sum", "0xFF minus the sum of all other bytes", "0xFF - sum(data)"),
        ("xor", "XOR of all other bytes", "xor(data)"),
        (
            "j1939-tsc1",
            "The 3 bits in TSC1 of J1939, over data, counter and CAN ID",
            "s = sum(data, id & 0xFF, id >> 8 & 0xFF, id >> 16 & 0xFF, id >> 24)\n"
            "((s >> 6 & 3) + (s >> 3) + s) & 7",
        ),
    )
}

OTHER = 0x0101  # changes both bytes of a data ID


# ---- The protection of one message


class Protector:
    """Writes and checks the protection of one message."""

    def __init__(
        self,
        message: Message,
        config: Protection,
        own: dict[str, OwnProfile] | None = None,
        folder: Path = Path("."),
    ) -> None:
        self.message = message
        self.config = config
        self.folder = folder
        self.checksum: Place | None = None
        self.counter: Place | None = None
        self.lowest = self.highest = 0
        self.fixed: list[tuple[str, Place, int]] = []  # fields that always have the same value
        self.ids: tuple[int, ...] = tuple(config.data_ids or ())
        self.autosar = AUTOSAR.get(config.profile)
        self.own = (own or {}).get(config.profile) or STANDARD.get(config.profile)
        last = message.length - 1 if config.last_byte is None else config.last_byte
        if not config.first_byte <= last < message.length:
            raise self._wrong(
                f"bytes {config.first_byte} to {last} are not in its {message.length} bytes"
            )
        self.first, self.last = config.first_byte, last
        if config.data_id is not None:
            if self.ids:
                raise self._wrong("write either `data_id` or `data_ids`")
            self.ids = (config.data_id,)
        if self.autosar:
            self._setup_autosar(self.autosar)
        elif self.own:
            self._setup_own(self.own)
        else:
            known = ", ".join([*(own or {}), *AUTOSAR, *STANDARD])
            raise self._wrong(f"there is no profile {config.profile}. There are: {known}")
        if self.counter and not self.lowest < self.highest <= self.counter.highest:
            raise self._wrong(
                f"the counter goes from {self.lowest} to {self.highest}, but it has "
                f"{len(self.counter.bits)} bits"
            )

    def _wrong(self, text: str) -> SpecError:
        return SpecError(f"protection of {self.message.name}: {text}")

    def _signal(self, name: str) -> Place:
        for signal in self.message.signals:
            if signal.name == name:
                return Place.of(signal)
        raise self._wrong(f"the message has no signal {name}")

    # ---- AUTOSAR

    def _setup_autosar(self, profile: Autosar) -> None:
        config, size = self.config, self.last - self.first + 1
        if config.values:
            raise self._wrong(f"`values` do not belong to {config.profile}")
        if config.offset % 8:
            raise self._wrong("`offset` is in bits, as in AUTOSAR. It must be a multiple of 8")
        if config.offset and profile.only_payload:
            raise self._wrong(f"{config.profile} always begins with its header, without `offset`")
        shortest = max(profile.shortest, config.offset // 8 + profile.size)
        if not shortest <= size <= profile.longest:
            raise self._wrong(
                f"{config.profile} needs {shortest} to {profile.longest} bytes, but {size} bytes "
                "are protected"
            )
        self._check_ids(profile)
        start = 8 * self.first + config.offset

        def place(field: tuple[int, int]) -> Place:
            return Place.at(start + field[0], field[1], profile.big_endian)

        self.highest = profile.highest
        self.checksum = self._header("checksum", place(profile.checksum), config.checksum)
        self.counter = self._header("counter", place(profile.counter), config.counter)
        if profile.length:
            self.fixed.append(("length", place(profile.length), size))
        if profile.data_id:
            self.fixed.append(("data ID", place(profile.data_id), self.ids[0]))
        if config.data_id_mode == "nibble":
            half = min(self.counter.bits) ^ 4  # the other half of the byte of the counter
            self.fixed.append(("data ID nibble", Place.at(half, 4), self.ids[0] >> 8))
        if config.profile == "e2e-p76":
            self.fixed.append(("unused bits", Place.at(start + 5, 3), 0))
        self._setup_method(profile, place)

    def _setup_method(self, profile: Autosar, place: Callable[[tuple[int, int]], Place]) -> None:
        config, end = self.config, 8 * profile.size
        given = (config.source_id, config.message_type, config.message_result)
        if not profile.message:
            if any(x is not None for x in given):
                raise self._wrong(
                    f"{config.profile} has no source ID, message type and message result"
                )
            return
        if config.source_id is None:
            raise self._wrong(f"{config.profile} needs `source_id`")
        if config.message_result == "error" and config.message_type != "response":
            raise self._wrong("only a response can have the message result `error`")
        value = (config.message_type == "response") << 30 | config.source_id
        value |= (config.message_result == "error") << 28
        self.fixed.append(("message type, result and source ID", place((end - 32, 32)), value))

    def _header(self, what: str, place: Place, name: str | None) -> Place:
        """The place of the profile. Those with a CRC-8 can also have others."""
        if not name:
            return place
        given = self._signal(name)
        small = self.autosar is not None and self.autosar.crc.width == 8
        if small and len(given.bits) == len(place.bits) and len(given.touches) == 1:
            if min(given.bits) % 4:
                raise self._wrong(f"{name} must begin at bit 0 or 4 of a byte")
            return given
        if set(given.bits) != set(place.bits):
            raise self._wrong(
                f"{self.config.profile} has the {what} in {place}, but {name} is in {given}"
            )
        return place  # the byte order is that of the profile

    def _check_ids(self, profile: Autosar) -> None:
        name, mode = self.config.profile, self.config.data_id_mode
        if mode != "both" and mode not in profile.modes:
            raise self._wrong(f"`data_id_mode: {mode}` does not belong to {name}")
        if not profile.id_bits:
            if self.ids:
                raise self._wrong(f"{name} has no data ID")
            return
        if profile.list:
            if len(self.ids) != 16:
                raise self._wrong(
                    f"{name} needs `data_ids` with 16 numbers, one for each value of the counter"
                )
        elif self.config.data_ids or not self.ids:
            raise self._wrong(f"{name} needs `data_id`")
        bits = {"low": 8, "nibble": 12}.get(mode, profile.id_bits)
        if any(x >> bits for x in self.ids):
            raise self._wrong(f"a data ID of {name} can have {bits} bits here")

    # ---- Others

    def _setup_own(self, profile: OwnProfile) -> None:
        config = self.config
        for name in ("offset", "source_id", "message_type", "message_result"):
            if getattr(config, name):
                raise self._wrong(f"`{name}` only belongs to profiles of AUTOSAR")
        if config.data_id_mode != "both":
            raise self._wrong("`data_id_mode` only belongs to profiles of AUTOSAR")
        if config.counter:
            self.counter = self._signal(config.counter)
            highest = profile.counter_max
            self.lowest = profile.counter_min
            self.highest = self.counter.highest if highest is None else highest
        calculates = bool(profile.formula or profile.python)
        if calculates != bool(config.checksum):
            raise self._wrong(
                "name the signal of the `checksum`"
                if calculates
                else f"{config.profile} calculates no checksum"
            )
        if not calculates and not self.counter:
            raise self._wrong("name the signal of the `counter`")
        if not config.checksum:
            return
        self.checksum = self._signal(config.checksum)
        if profile.python:
            file = profile.python.rpartition(":")[0]
            if not file or not (self.folder / file).is_file():
                raise self._wrong(f"write file.py:function. There is no file {file!r}")
            return
        formula = self._formula
        known = set(self._values(bytes(self.message.length), 0, self.ids))
        if missing := [x for x in formula.names if x not in known]:
            raise self._wrong(f"{config.profile} needs {', '.join(missing)} in `values`")
        try:
            self._calculate(bytes(self.message.length), self.lowest, self.ids)
        except SpecError as error:  # what only shows when it runs
            raise self._wrong(str(error)) from error

    @cached_property
    def _formula(self) -> Formula:
        assert self.own and self.own.formula
        try:
            return Formula(self.own.formula)
        except SpecError as error:
            raise self._wrong(str(error)) from error

    @cached_property
    def _function(self) -> Callable[[bytes, dict[str, Value]], int]:
        """Loaded when a run needs it, so that nothing of a project runs on the server."""
        assert self.own and self.own.python
        file, _, name = self.own.python.rpartition(":")
        spec = importlib.util.spec_from_file_location(Path(file).stem, self.folder / file)
        if not spec or not spec.loader:
            raise self._wrong(f"{file} is not a Python file")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if not callable(function := getattr(module, name, None)):
            raise self._wrong(f"{file} has no function {name}")
        return function

    def _values(self, frame: bytes, counter: int, ids: tuple[int, ...]) -> dict[str, Value]:
        """What a formula and a function can use besides the bytes"""
        values: dict[str, Value] = dict(
            self.message.decode(frame, decode_choices=False, scaling=False)  # type: ignore
        )
        if self.counter:
            values["Counter"] = counter
        if len(ids) == 1:
            values["DataID"] = ids[0]
        elif ids:
            values["DataIDList"] = list(ids)
        return values | self.config.values

    # ---- Calculate

    def _calculate(self, frame: bytes, counter: int, ids: tuple[int, ...]) -> int:
        """`frame` is the whole message, in which the checksum is 0."""
        assert self.checksum
        left_out = self.checksum.touches if self.checksum.whole else []
        data = bytes(frame[i] for i in range(self.first, self.last + 1) if i not in left_out)
        if self.autosar:
            return self.autosar.crc(
                self.autosar.content(data, ids, counter, self.config.data_id_mode)
            )
        assert self.own
        values = self._values(frame, counter, ids)
        if self.own.formula:
            result = self._formula(data, frame, self.message.frame_id, values)
        else:
            more: dict[str, Value] = {"frame": list(frame), "id": self.message.frame_id}
            try:
                result = int(self._function(data, values | more))
            except SpecError:
                raise
            except Exception as error:  # code of the project
                raise self._wrong(f"{self.own.python}: {type(error).__name__}: {error}") from error
        return result & self.checksum.highest

    def protect(self, data: bytes, counter: int, error: Error | None = None) -> bytes:
        """`data` is the encoded message. The error is one of a sender that does something wrong,
        so the rest of the protection is right."""
        result, ids = bytearray(data), self.ids
        if error == "data_id":
            ids = tuple(x ^ (OTHER if x > 0xFF or not self._short else 1) for x in ids)
        if self.counter:
            self.counter.write(result, counter)
        for what, place, value in self.fixed:
            if error == "length_field" and what == "length":
                value += 1
            elif error == "data_id" and what == "data ID":
                value = ids[0]
            elif error == "data_id" and what == "data ID nibble":
                value = ids[0] >> 8
            place.write(result, value)
        if self.checksum:
            self.checksum.write(result, 0)
            value = self._calculate(bytes(result), counter, ids)
            self.checksum.write(result, value ^ self.checksum.highest * (error == "checksum"))
        return bytes(result)

    @property
    def _short(self) -> bool:
        """Whether a data ID has only one byte"""
        if self.autosar:
            return self.autosar.id_bits == 8 or self.config.data_id_mode == "low"
        return all(x <= 0xFF for x in self.ids)

    def cannot(self, error: Error) -> str:
        """Why this protection cannot have an error, or nothing"""
        name = self.message.name
        if error == "checksum" and not self.checksum:
            return f"{name} has no checksum"
        if error in ("counter", "counter_jump") and not self.counter:
            return f"{name} has no counter"
        if error == "length_field" and not any(x[0] == "length" for x in self.fixed):
            return f"{self.config.profile} of {name} has no field for the length"
        if error == "data_id":
            formula = self.own and self.own.formula and self._formula.names
            if not self.ids or (formula and not {"DataID", "DataIDList"} & set(formula)):
                return f"{name} has no data ID"
        return ""

    # ---- Counter

    def next(self, counter: int | None, steps: int = 1) -> int:
        """The first value is the lowest one."""
        if counter is None:
            return self.lowest
        return self.lowest + (counter - self.lowest + steps) % self.span

    @property
    def span(self) -> int:
        return self.highest - self.lowest + 1

    def distance(self, before: int, now: int) -> int:
        """1 is right, 0 means that the counter stands still."""
        return (now - before) % self.span

    def counter_of(self, data: bytes) -> int:
        return self.counter.read(data) if self.counter else 0

    # ---- Check

    def wrong(self, data: bytes) -> str:
        """What is wrong in a received message, or nothing"""
        if len(data) != self.message.length:
            return f"{len(data)} bytes instead of {self.message.length}"
        counter = self.counter_of(data)
        if self.counter and not self.lowest <= counter <= self.highest:
            return f"counter {counter}, but it goes from {self.lowest} to {self.highest}"
        for what, place, value in self.fixed:
            if (found := place.read(data)) != value:
                return f"{what} {_hex(found, place)} instead of {_hex(value, place)}"
        if self.checksum:
            found = self.checksum.read(data)
            right = self.checksum.read(self.protect(data, counter))
            if found != right:
                return (
                    f"checksum {_hex(found, self.checksum)} instead of {_hex(right, self.checksum)}"
                )
        return ""

    def __str__(self) -> str:
        parts = [self.config.profile, f"bytes {self.first} to {self.last}"]
        if self.checksum:
            parts.append(f"checksum in {self.checksum}")
        if self.counter:
            parts.append(f"counter in {self.counter}, {self.lowest} to {self.highest}")
        return ", ".join(parts)


def _hex(value: int, place: Place) -> str:
    return f"0x{value:0{(len(place.bits) + 3) // 4}X}"


def fitting(wrong: Protector, frames: list[bytes]) -> list[str]:
    """Other settings that are right for all of these frames, to find a mistake in a project"""
    config, found = wrong.config, []
    given = config.data_id
    ways: list[dict[str, Any]] = [{"profile": name} for name in STANDARD]
    for name, profile in AUTOSAR.items():
        if profile.list:
            ways.append({"profile": name, "data_ids": config.data_ids})
        elif not profile.id_bits:
            ways.append({"profile": name})
        elif given is not None:
            ids = [given]
            if profile.id_bits == 16 and given <= 0xFFFF:  # its bytes the other way round
                ids.append((given & 0xFF) << 8 | given >> 8)
            for mode in profile.modes or ("both",):
                ways += [{"profile": name, "data_id_mode": mode, "data_id": x} for x in ids]
    for way in ways:
        change = {"data_id": None, "data_ids": None, "data_id_mode": "both"} | way
        try:
            other = Protector(wrong.message, config.model_copy(update=change))
        except SpecError:
            continue  # it does not belong to this message
        if not any(other.wrong(x) for x in frames):
            shown = {k: f"0x{v:04X}" if k == "data_id" else v for k, v in way.items()}
            found.append(", ".join(f"{k}: {v}" for k, v in shown.items() if k != "data_ids"))
    return found
