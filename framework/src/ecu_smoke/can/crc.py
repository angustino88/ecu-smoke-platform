"""CRCs, with the numbers as in the usual lists of CRCs."""

from functools import lru_cache
from typing import NamedTuple


class Crc(NamedTuple):
    width: int
    polynomial: int
    start: int
    final: int
    reflected: bool = False

    def __call__(self, data: bytes) -> int:
        width, table = self.width, _table(self.width, self.polynomial, self.reflected)
        if self.reflected:
            value = _mirror(self.start, width)
            for byte in data:
                value = value >> 8 ^ table[(value ^ byte) & 0xFF]
        else:
            value, mask = self.start, (1 << width) - 1
            for byte in data:
                value = (value << 8 ^ table[value >> width - 8 ^ byte]) & mask
        return value ^ self.final


def _mirror(value: int, width: int) -> int:
    return int(f"{value:0{width}b}"[::-1], 2)


@lru_cache(256)
def _table(width: int, polynomial: int, reflected: bool) -> tuple[int, ...]:
    """What each value of a byte adds to the CRC"""
    mirrored, mask = _mirror(polynomial, width), (1 << width) - 1
    result = []
    for value in range(256):
        if reflected:
            for _ in range(8):
                value = value >> 1 ^ (mirrored if value & 1 else 0)
        else:
            value <<= width - 8
            for _ in range(8):
                value = (value << 1 ^ (polynomial if value >> width - 1 else 0)) & mask
        result.append(value)
    return tuple(result)


# As the CRC library of AUTOSAR has them. Profile 1 changes the start and the final value.
CRC8_J1850 = Crc(8, 0x1D, 0xFF, 0xFF)
CRC8_P01 = Crc(8, 0x1D, 0, 0)
CRC8_H2F = Crc(8, 0x2F, 0xFF, 0xFF)
CRC16 = Crc(16, 0x1021, 0xFFFF, 0)
CRC32_P4 = Crc(32, 0xF4ACFB13, 0xFFFFFFFF, 0xFFFFFFFF, True)
CRC32_J1939 = Crc(32, 0x6938392D, 0xFFFFFFFF, 0)
CRC64 = Crc(64, 0x42F0E1EBA9EA3693, (1 << 64) - 1, (1 << 64) - 1, True)
