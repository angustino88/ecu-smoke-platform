"""Reads the list of the SNOOPer trace that TRACE32 has printed as CSV.

"record","address","data","ti.back","mark","var"
"-0000000002","D:70000100","0000002A","0.010000","----","Speed","42",
"-0000000001","D:70000104","01","0.000020","----","Door","OPEN","1",
"""

import csv
import re

from ecu_smoke.drivers.base import Samples, Value
from ecu_smoke.errors import BenchError

_FACTOR = {"": 1.0, "s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9}


def address_of(text: str) -> int:
    """From D:0x70000100, or without the class or the 0x"""
    try:
        return int(text.rpartition(":")[2], 16)
    except ValueError as error:
        raise BenchError(f"TRACE32: {text!r} is not an address") from error


def read_list(text: str, names: dict[int, str], records: int) -> Samples:
    """`names`: the variable of each address. `records`: how many TRACE32 says that there are.
    A row that is not understood is an error, because a gap could hide a wrong value."""
    samples: Samples = {name: [] for name in names.values()}
    time, count = 0.0, 0
    for row in csv.reader(text.splitlines(), skipinitialspace=True):
        cells = [cell.strip() for cell in row]
        if not cells or not re.fullmatch(r"[+-]?\d+", cells[0]):
            continue  # the title and the names of the columns
        try:
            address, data, back, _, _, *values = cells[1:-1] if cells[-1] == "" else cells[1:]
            if len(values) not in (1, 2):  # an array or a structure
                raise ValueError(values)
            name = names[address_of(address)]
            value = _number(values, data)
            # The first one says how long ago something was that is not in the list
            time += _seconds(back) if count else 0.0
        except (ValueError, KeyError) as error:
            raise BenchError(f"TRACE32: cannot read this record: {','.join(row)}") from error
        samples[name].append((time, value))
        count += 1
    if count != records:
        raise BenchError(f"TRACE32 has printed {count} of {records} records")
    if missing := [name for name, found in samples.items() if not found]:
        raise BenchError(f"TRACE32 has recorded no value of {', '.join(missing)}")
    return samples


def _number(values: list[str], data: str) -> Value:
    """The last text is the value. A name without a number, such as TRUE: the bytes in `data`"""
    for convert in (int, float):
        try:
            return convert(values[-1])
        except ValueError:
            pass
    return int(data, 16)


def _seconds(text: str) -> float:
    match = re.fullmatch(r"([\d.]*)\s*(s|ms|us|ns|)", text)
    if not match:
        raise ValueError(text)
    return float(match[1] or 0) * _FACTOR[match[2]]
