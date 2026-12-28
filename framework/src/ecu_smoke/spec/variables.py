"""`${name}` in a test file.

`${row.dtc}` is the value itself, with its type. Inside a longer text it becomes text, and a format
can follow: `"22 ${row.did:04X}"`.

`${saved.name}` is a value that a step of the same test has stored. It is known only while the test
runs, so it stays as it is until then.
"""

import re
from collections.abc import Mapping
from typing import Any

from ecu_smoke.errors import NotSetUp, SpecError

_REFERENCE = re.compile(r"\$\{([A-Za-z_]\w*(?:\.\w+)*)(?::([^}]+))?\}")
SAVED = "saved."


def lookup(name: str, scope: Mapping[str, Any]) -> Any:
    value: Any = scope
    for part in name.split("."):
        if not isinstance(value, Mapping) or value.get(part) is None:
            raise NotSetUp(f"{name} is missing in the project data")
        value = value[part]
    return value


def has_saved(value: Any) -> bool:
    return any(name.startswith(SAVED) for name in references(value))


def references(value: Any) -> set[str]:
    if isinstance(value, Mapping):
        return set().union(*(references(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(references(v) for v in value))
    return {m[1] for m in _REFERENCE.finditer(value)} if isinstance(value, str) else set()


def resolve(value: Any, scope: Mapping[str, Any], keep_saved: bool = True) -> Any:
    if isinstance(value, Mapping):
        return {k: resolve(v, scope, keep_saved) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, scope, keep_saved) for v in value]
    if not isinstance(value, str):
        return value

    whole = _REFERENCE.fullmatch(value)
    if whole and not whole[2]:
        if keep_saved and whole[1].startswith(SAVED):
            return value
        return lookup(whole[1], scope)

    def text(match: re.Match[str]) -> str:
        if keep_saved and match[1].startswith(SAVED):
            return match[0]
        found = lookup(match[1], scope)
        try:
            return format(found, match[2] or "")
        except (ValueError, TypeError) as error:
            raise SpecError(f"{match[0]}: {found!r} does not fit this format") from error

    return _REFERENCE.sub(text, value)
