"""Checks the values and lists of a project against what the tests have declared."""

from collections.abc import Iterator, Mapping
from difflib import get_close_matches
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter, ValidationError

from ecu_smoke.spec.models import Parameter, Rows
from ecu_smoke.spec.types import Did, Dtc, HexBytes, parse_count, parse_duration

if TYPE_CHECKING:
    from ecu_smoke.spec.models import Project

_FIXED: dict[str, TypeAdapter[Any]] = {
    "did": TypeAdapter(Did),
    "dtc": TypeAdapter(Dtc),
    "bytes": TypeAdapter(HexBytes),
}
TEXTS = ("text", "message", "signal", "variable", "rail", "line")


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{value!r} is not a number")
    return value


def _count(value: Any) -> float:
    found = parse_count(value)
    if isinstance(found, bool) or not isinstance(found, int):
        raise ValueError(f"{value!r} is not a whole number")
    return found


def _one(kind: str, value: Any) -> float | None:
    """Raises ValueError. Returns what `min` and `max` are compared with."""
    if kind == "number":
        return _number(value)
    if kind == "count":
        return _count(value)
    if kind == "time":
        return parse_duration(value)
    if kind == "flag" and not isinstance(value, bool):
        raise ValueError(f"{value!r} is neither true nor false")
    if kind in TEXTS and (not isinstance(value, str) or not value):
        raise ValueError(f"{value!r} is not a name or a text")
    if kind == "steps" and not isinstance(value, list):
        raise ValueError("expected a list of steps")
    if kind in _FIXED:
        try:
            _FIXED[kind].validate_python(value)
        except ValidationError as error:
            raise ValueError(error.errors()[0]["msg"].removeprefix("Value error, ")) from error
    if kind == "dtcs":
        for item in value if isinstance(value, list) else [value]:
            _one("dtc", item)
    return None


def shown(value: Any, kind: str = "") -> str:
    """As people write it: YAML reads 0xF190 as a number."""
    if value is None:
        return ""
    digits = {"did": 4, "dtc": 6, "dtcs": 6}.get(kind)
    if isinstance(value, list) and digits:
        return ", ".join(shown(item, "dtc") for item in value) or "none"
    if isinstance(value, int) and digits:
        return f"0x{value:0{digits}X}"
    return str(value)


def problems_of(parameter: Parameter, value: Any, place: str) -> Iterator[str]:
    """What is wrong with a value, with the place"""
    if value is None or isinstance(value, str) and "${" in value:
        return  # missing, or known only when the test is planned
    if parameter.type == "group":
        yield from _fields(parameter.fields, value, place)
        return
    if parameter.type == "rows":
        if not isinstance(value, list):
            yield f"{place}: expected a list"
            return
        for number, row in enumerate(value, 1):
            yield from _fields(parameter.fields, row, f"{place}[{number}]")
        return
    try:
        found = _one(parameter.type, value)
    except ValueError as error:
        yield f"{place}: {error}"
        return
    if parameter.choices and value not in parameter.choices:
        yield f"{place}: {value!r} is not one of {', '.join(map(str, parameter.choices))}"
    unit = " s" if parameter.type == "time" else f" {parameter.unit}".rstrip()
    if found is not None and parameter.min is not None and found < parameter.min:
        yield f"{place}: {value} is less than {parameter.min:g}{unit}"
    if found is not None and parameter.max is not None and found > parameter.max:
        yield f"{place}: {value} is more than {parameter.max:g}{unit}"


def _fields(fields: Mapping[str, Parameter], row: Any, place: str) -> Iterator[str]:
    if not isinstance(row, Mapping):
        yield f"{place}: expected names with their values"
        return
    for name, value in row.items():
        if name in fields:
            yield from problems_of(fields[name], value, f"{place}.{name}")
        elif fields and name != "name":
            near = get_close_matches(str(name), fields, 1)
            hint = f". Did you mean {near[0]}?" if near else ""
            yield f"{place}: there is no field {name}{hint}"
    for name, field in fields.items():
        if field.needed and row.get(name) is None:
            yield f"{place}: {name} is missing"


def check_data(
    parameters: Mapping[str, Parameter], lists: Mapping[str, Rows], project: Project
) -> list[str]:
    """Only what is there. A missing value makes a test "not set up", which is no mistake."""
    found: list[str] = []
    for name, parameter in parameters.items():
        found += problems_of(parameter, project.values.get(name), f"values.{name}")
    for choice, adjustment in project.adjust.items():
        for name, value in adjustment.values.items():
            place = f"adjust.{choice}.values.{name}"
            if name in parameters:
                found += problems_of(parameters[name], value, place)
    for name, info in lists.items():
        rows = project.lists.get(name)
        for number, row in enumerate(rows if isinstance(rows, list) else [], 1):
            who = row.get("name", number) if isinstance(row, Mapping) else number
            found += _fields(info.fields, row, f"lists.{name}, {who}")
    return found
