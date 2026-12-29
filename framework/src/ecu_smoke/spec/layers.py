"""Puts the data of all layers and of the project on top of each other.

The base team, a customer team and a project team each keep only what is theirs. The layer above
counts, and `Project.origin` remembers who has given each value.
"""

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import Version

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.models import Layer, Project

IDENTITY = {"project", "title", "layers", "needs", "platform_tests"}
"""What only a project can say about itself"""


def _rows(value: Any) -> bool:
    """A list whose rows have names, so that a layer above can change one of them"""
    return isinstance(value, list) and all(isinstance(r, Mapping) and r.get("name") for r in value)


def merge(
    below: Mapping[str, Any],
    above: Mapping[str, Any],
    who: str,
    origin: dict[str, str],
    place: str = "",
) -> dict[str, Any]:
    """Fields of a mapping and rows with a name are merged one by one. Everything else is replaced.
    `null` takes away what a layer below has given."""
    result = dict(below)
    for key, value in above.items():
        here = f"{place}.{key}" if place else str(key)
        old = result.get(key)
        if isinstance(value, Mapping) and isinstance(old, Mapping):
            result[key] = merge(old, value, who, origin, here)
            continue
        if old and _rows(old) and _rows(value):
            result[key] = _merge_rows(old, value, who, origin, here)
            continue
        if key in result:
            _forget(origin, here)
        if value is None:
            result.pop(key, None)
            continue
        origin[here] = who
        result[key] = merge({}, value, who, {}) if isinstance(value, Mapping) else value
    return result


def _merge_rows(
    below: list[Any], above: list[Any], who: str, origin: dict[str, str], place: str
) -> list[Any]:
    rows = {row["name"]: row for row in below}
    for row in above:
        here = f"{place}.{row['name']}"
        if row["name"] in rows:
            rows[row["name"]] = merge(rows[row["name"]], row, who, origin, here)
        else:
            origin[here] = who
            rows[row["name"]] = dict(row)
    return list(rows.values())


def _forget(origin: dict[str, str], place: str) -> None:
    for name in [name for name in origin if name == place or name.startswith(f"{place}.")]:
        del origin[name]


def without_left_out(data: dict[str, Any]) -> dict[str, Any]:
    """A layer above takes a row away with `{name: X, leave_out: reason}`."""
    lists = data.get("lists")
    if not isinstance(lists, Mapping):
        return data
    kept = {
        name: [r for r in rows if not (isinstance(r, Mapping) and r.get("leave_out"))]
        if isinstance(rows, list)
        else rows
        for name, rows in lists.items()
    }
    return data | {"lists": kept}


def fits(version: str, wanted: str) -> bool:
    """`1.2.0` is exactly this version, `>=1.2,<2` is a range."""
    try:
        exact = wanted.strip()[:1].isdigit()
        return Version(version) in SpecifierSet(f"=={wanted}" if exact else wanted)
    except InvalidSpecifier as error:
        raise SpecError(f"{wanted!r} is not a version. Write 1.2.0 or >=1.2,<2") from error


def check_needs(who: str, needs: Mapping[str, str], layers: Iterable[Layer]) -> None:
    from ecu_smoke import __version__

    there = {layer.key: layer.info.version for layer in layers} | {"framework": __version__}
    for name, wanted in needs.items():
        if name not in there:
            raise SpecError(f"{who} needs {name}, but the project does not use this layer")
        if not fits(there[name], wanted):
            raise SpecError(f"{who} needs {name} {wanted}, but here is version {there[name]}")


def folders_of(project: Mapping[str, Any], file: Path, below: Iterable[Path]) -> list[Path]:
    """The folders from the command line or the server first, then those that the project names"""
    named = project.get("layers") or []
    if not isinstance(named, list):
        raise SpecError(f"{file}: layers: write a list of folders")
    found: dict[Path, None] = {}
    for folder in [*below, *(file.parent / str(name) for name in named)]:
        found.setdefault(folder.resolve(), None)
    return list(found)


def shareable() -> set[str]:
    """What a layer can have in its defaults.yaml"""
    return {name for name, f in Project.model_fields.items() if not f.exclude} - IDENTITY
