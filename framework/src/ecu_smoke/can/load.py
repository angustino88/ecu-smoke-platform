"""How long a frame occupies the bus, with every stuff bit, after ISO 11898-1.

A bus load that is only estimated is off by up to 20 %, which is too much to check a limit.
"""

import can

TAIL = (
    13  # delimiter and slot of the acknowledge, delimiter of the CRC, end, and the pause after it
)


def _bits(value: int, length: int) -> list[int]:
    return [value >> place & 1 for place in range(length - 1, -1, -1)]


def _stuffed(bits: list[int]) -> int:
    """How many stuff bits: one after five equal bits, and it counts for the next five"""
    found, same, last = 0, 0, -1
    for bit in bits:
        same = same + 1 if bit == last else 1
        last = bit
        if same == 5:
            found, same, last = found + 1, 1, 1 - bit
    return found


def _crc15(bits: list[int]) -> int:
    register = 0
    for bit in bits:
        top = register >> 14 & 1
        register = register << 1 & 0x7FFF
        if bit ^ top:
            register ^= 0x4599
    return register


def _identifier(can_id: int, extended: bool) -> list[int]:
    """From the start bit to the last bit of the ID"""
    if not extended:
        return [0, *_bits(can_id, 11)]
    return [0, *_bits(can_id >> 18, 11), 1, 1, *_bits(can_id & 0x3FFFF, 18)]


def classic_bits(can_id: int, data: bytes, extended: bool = False, remote: bool = False) -> int:
    size = len(data)
    kind = [int(remote), 0, 0]  # remote, ID extension or reserved, reserved
    head = [*_identifier(can_id, extended), *kind, *_bits(size, 4)]
    bits = [*head, *(bit for byte in data for bit in _bits(byte, 8))]
    bits += _bits(_crc15(bits), 15)
    return len(bits) + _stuffed(bits) + TAIL


def fd_bits(can_id: int, data: bytes, extended: bool = False) -> tuple[int, int]:
    """Bits with the normal bit rate, and bits that can be faster"""
    # remote substitution, (ID extension), FD format, reserved, bit rate switch
    start = [*_identifier(can_id, extended), *([0, 1, 0, 1] if extended else [0, 0, 1, 0, 1])]
    size = can.util.len2dlc(len(data))
    middle = [0, *_bits(size, 4), *(bit for byte in data for bit in _bits(byte, 8))]
    stuffed, before = _stuffed([*start, *middle]), _stuffed(start)
    crc = 4 + (17 if len(data) <= 16 else 21)  # with the count of the stuff bits
    fixed = 1 + (crc - 1) // 4  # one before the CRC field and one after each four bits
    return len(start) + before + TAIL - 1, len(middle) + stuffed - before + crc + fixed + 1


def seconds(message: can.Message, bitrate: int, data_bitrate: int | None = None) -> float:
    if not message.is_fd:
        bits = classic_bits(
            message.arbitration_id,
            b"" if message.is_remote_frame else bytes(message.data),
            message.is_extended_id,
            message.is_remote_frame,
        )
        return bits / bitrate
    slow, fast = fd_bits(message.arbitration_id, bytes(message.data), message.is_extended_id)
    faster = data_bitrate if message.bitrate_switch and data_bitrate else bitrate
    return slow / bitrate + fast / faster
