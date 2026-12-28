"""Counter and checksum in messages.

`e2e-p01` is E2E profile 1 of AUTOSAR with both bytes of the data ID (E2E_P01_DATAID_BOTH). For
another profile, register a function that calculates the checksum:

    PROFILES["my-profile"] = Profile(checksum=my_function, counter_max=15)
"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    checksum: Callable[[int, bytes], int]  # (data ID, message without the byte of the checksum)
    counter_max: int


def crc8_j1850(data: bytes, start: int = 0x00) -> int:
    crc = start
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1 ^ 0x1D) & 0xFF if crc & 0x80 else crc << 1
    return crc


def e2e_p01(data_id: int, data: bytes) -> int:
    return crc8_j1850(data_id.to_bytes(2, "little") + data)


PROFILES = {"e2e-p01": Profile(checksum=e2e_p01, counter_max=14)}
