"""Values with a unit or a fixed format, as people write them in YAML."""

import re
from typing import Annotated, Any

from pydantic import BeforeValidator, Field, WithJsonSchema

_UNIT = r"\d+(?:\.\d+)?\s*(?:ms|s|min|h)(?:\s*\*\s*\d+(?:\.\d+)?)?"
_DURATION = re.compile(rf"\s*{_UNIT}(?:\s*\+\s*{_UNIT})*\s*")
_TERM = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|min|h)(?:\s*\*\s*(\d+(?:\.\d+)?))?")
_FACTOR = {"ms": 0.001, "s": 1.0, "min": 60.0, "h": 3600.0}


def parse_duration(value: Any) -> float:
    """Seconds, from `500ms`, `300ms + 1s` or `300ms * 0.5`.

    A number without a unit is refused, because nobody can see whether it is ms or s.
    """
    if not isinstance(value, str) or not _DURATION.fullmatch(value):
        raise ValueError(f"{value!r} is not a time. Write a number with ms, s, min or h: 500ms")
    return sum(
        float(number) * _FACTOR[unit] * float(factor or 1)
        for number, unit, factor in _TERM.findall(value)
    )


def parse_count(value: Any) -> Any:
    """A whole number, also from `3 + 1` or `3 - 1`, which a placeholder can produce."""
    match = (
        re.fullmatch(r"\s*(\d+)\s*(?:([+-])\s*(\d+))?\s*", value)
        if isinstance(value, str)
        else None
    )
    if not match:
        return value
    second = int(match[3] or 0)
    return int(match[1]) + (second if match[2] == "+" else -second)


def format_duration(seconds: float) -> str:
    return f"{seconds * 1000:g} ms" if seconds < 1 else f"{seconds:g} s"


def parse_bytes(value: Any) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        try:
            return bytes.fromhex(value)
        except ValueError:
            pass
    raise ValueError(f'{value!r} is not a list of bytes. Write hex digits in quotes: "22 F1 90"')


def _number(value: Any) -> Any:
    """YAML reads 0xF190 as a number. In quotes, or from a table, it is a text."""
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]+", value.strip()):
        return int(value, 16)
    return value


def _hex(digits: int, example: str) -> WithJsonSchema:
    return WithJsonSchema(
        {"type": "string", "pattern": f"^0x[0-9A-Fa-f]{{1,{digits}}}$", "examples": [example]}
    )


Duration = Annotated[
    float,
    BeforeValidator(parse_duration),
    WithJsonSchema({"type": "string", "pattern": _DURATION.pattern, "examples": ["500ms"]}),
]
HexBytes = Annotated[
    bytes,
    BeforeValidator(parse_bytes),
    WithJsonSchema({"type": "string", "examples": ["22 F1 90"]}),
]
Byte = Annotated[int, BeforeValidator(_number), Field(ge=0, le=0xFF), _hex(2, "0x31")]
Count = Annotated[int, BeforeValidator(parse_count), Field(ge=0)]
Did = Annotated[int, BeforeValidator(_number), Field(ge=0, le=0xFFFF), _hex(4, "0xF190")]
Dtc = Annotated[int, BeforeValidator(_number), Field(ge=0, le=0xFFFFFF), _hex(6, "0x9A0113")]
CanId = Annotated[int, BeforeValidator(_number), Field(ge=0, le=0x1FFFFFFF), _hex(8, "0x7E0")]
DataId = Annotated[int, BeforeValidator(_number), Field(ge=0, le=0xFFFFFFFF), _hex(8, "0x0123")]
