"""Fault memory: reads the status of DTCs and freeze frames."""

from dataclasses import dataclass

from ecu_smoke.errors import CheckFailed
from ecu_smoke.uds.client import UdsClient, positive

# Bits of the status byte in ISO 14229-1, with the names that test files use
BITS = {
    "test_failed": 0x01,
    "failed_this_cycle": 0x02,
    "pending": 0x04,
    "confirmed": 0x08,
    "not_completed_since_clear": 0x10,
    "failed_since_clear": 0x20,
    "not_completed_this_cycle": 0x40,
    "warning": 0x80,
}


def status_text(status: int) -> str:
    names = [name for name, bit in BITS.items() if status & bit]
    return f"0x{status:02X} ({', '.join(names) or 'no bit'})"


def read_all(client: UdsClient, mask: int = 0xFF) -> dict[int, int]:
    """Status of each DTC that has one of the bits in the mask"""
    request = bytes([0x19, 0x02, mask])
    answer = positive(client.request(request), request)
    if len(answer) < 2 or answer[0] != 0x02 or (len(answer) - 2) % 4:
        raise CheckFailed(f"19 02 was answered with a wrong length: {answer.hex(' ')}")
    rows = answer[2:]
    return {int.from_bytes(rows[i : i + 3]): rows[i + 3] for i in range(0, len(rows), 4)}


@dataclass(frozen=True)
class FreezeFrame:
    record: int
    status: int
    count: int  # of identifiers
    data: bytes


def freeze_frame(client: UdsClient, dtc: int, record: int = 0xFF) -> FreezeFrame | None:
    request = b"\x19\x04" + dtc.to_bytes(3) + bytes([record])
    answer = positive(client.request(request), request)
    if len(answer) < 5 or answer[1:4] != dtc.to_bytes(3):
        raise CheckFailed(f"19 04 was answered with {answer.hex(' ')}")
    if len(answer) < 7:
        return None
    return FreezeFrame(answer[5], answer[4], answer[6], answer[7:])


def split_identifiers(data: bytes, lengths: dict[int, int]) -> dict[int, bytes]:
    """A freeze frame does not say how long each identifier is, so the project has to."""
    result: dict[int, bytes] = {}
    place = 0
    while place + 2 <= len(data):
        did = int.from_bytes(data[place : place + 2])
        if did not in lengths:
            raise CheckFailed(f"identifier 0x{did:04X} is not expected in the freeze frame")
        end = place + 2 + lengths[did]
        if end > len(data):
            raise CheckFailed(f"the freeze frame ends within identifier 0x{did:04X}")
        result[did] = data[place + 2 : end]
        place = end
    return result
