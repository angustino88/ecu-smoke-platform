"""First files of a project or a layer, written from what the tests below have declared."""

import os
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml

from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.layers import merge
from ecu_smoke.spec.models import Parameter, giver
from ecu_smoke.spec.parameters import shown


def _inline(value: Any) -> str:
    text = yaml.safe_dump(value, default_flow_style=True, width=1000, allow_unicode=True)
    return text.removesuffix("...\n").strip()


_NAME = Parameter.model_validate({"type": "text", "about": "Name of the row, for the report"})


def _what(p: Parameter, needed: bool = False) -> str:
    """Kind, limits and meaning, for the comment behind a value"""
    kind = {"any": "", "dtcs": "list of DTCs", "did": "identifier"}.get(p.type, p.type)
    low = f"from {p.min:g}" if p.min is not None else ""
    high = f"up to {p.max:g}" if p.max is not None else ""
    unit = "s" if p.type == "time" and (low or high) else p.unit
    kind = " ".join(filter(None, [kind, low, high, unit]))
    if needed and p.needed:
        kind = f"{kind}, needed".lstrip(", ")
    return ": ".join(filter(None, [kind, p.about]))


def _line(depth: int, name: str, value: str, comment: str) -> str:
    start = f"#   {'  ' * depth}{name}: {value}".rstrip()
    return f"{start.ljust(38)}  # {comment}" if comment else start


def _nested(depth: int, name: str, p: Parameter) -> Iterator[str]:
    yield _line(depth, name, "", _what(p, needed=True))
    yield from _fields(depth + 1, p.fields, rows=p.type == "rows")


def _fields(depth: int, fields: Mapping[str, Parameter], rows: bool) -> Iterator[str]:
    """`rows`: the first field starts a row of a list"""
    for number, (name, p) in enumerate(fields.items()):
        shift = f"- {name}" if rows and number == 0 else f"  {name}" if rows else name
        if p.fields:
            yield from _nested(depth + rows, name, p)
        else:
            default = "" if p.default is None else _text(p, p.default)
            yield _line(depth, shift, default, _what(p, needed=True))


def _text(p: Parameter, value: Any) -> str:
    return shown(value, p.type) if p.type in ("did", "dtc") else _inline(value)


def _above(folder: Path, layer: Path) -> str:
    return Path(os.path.relpath(layer, folder)).as_posix()


def _versions(tests: TestSet) -> dict[str, str]:
    """From the version of today up to the next one that can break something"""
    return {
        x.key: f">={x.info.version},<{int(x.info.version.split('.')[0]) + 1}" for x in tests.layers
    }


def project(name: str, folder: Path, tests: TestSet, first: int) -> str:
    """`first`: how many of the layers the command line or the server adds by itself"""
    given: dict[str, Any] = {}
    origin: dict[str, str] = {}
    for layer in tests.layers:
        given = merge(given, layer.defaults, layer.key, origin)
    lines = [
        "# Written by `ecu-smoke new project`. Take the # away where your ECU has it. A test with",
        "# missing data is shown as not set up, so you can start small.",
        f"project: {_inline(name)}",
        'title: ""',
    ]
    if named := [_above(folder, layer.folder) for layer in tests.layers[first:]]:
        lines.append(f"layers: {_inline(named)}")
    lines += [
        f"needs: {_inline(_versions(tests))}",
        "build: {sw_version: 0.0.0}",
        "",
        *_connection(given, origin),
        "",
        "values: {}",
    ]
    for key, p in tests.parameters.items():
        value, who = given.get("values", {}).get(key), giver(origin, f"values.{key}")
        if value is not None:
            lines.append(_line(0, key, _text(p, value), f"from {who}. {_what(p)}"))
        elif p.fields:
            lines += _nested(0, key, p)
        else:
            lines += _fields(0, {key: p}, rows=False)
    lines += ["", "lists: {}"]
    for key, info in tests.lists.items():
        lines.append(_line(0, key, "", info.about))
        lines += _fields(1, {"name": _NAME, **info.fields}, rows=True)
    return "\n".join([*lines, "", *_REST]) + "\n"


def _connection(given: Mapping[str, Any], origin: Mapping[str, str]) -> Iterator[str]:
    """Buses and diagnosis, without what a layer says about them"""
    buses = given.get("buses") or {"body": {}}
    yield "# buses:"
    for bus, said in buses.items():
        yield _said(f"#   {bus}:", said, origin, f"buses.{bus}")
        for name, line in _BUS.items():
            if name not in said:
                yield from line.split("\n")
    said = given.get("uds") or {}
    yield ""
    yield _said("# uds:", said, origin, "uds")
    if "bus" not in said:
        yield f"#   bus: {next(iter(buses))}"
    yield from (line for name, line in _UDS.items() if name not in said)


def _said(start: str, said: Mapping[str, Any], origin: Mapping[str, str], place: str) -> str:
    who = sorted({giver(origin, f"{place}.{name}") for name in said})
    from_layers = f"{', '.join(said)} from {', '.join(who)}"
    return f"{start.ljust(33)}# {from_layers}" if said else start


_BUS = {
    "database": "#     database: can/my.dbc         # or ARXML",
    "node": "#     node: MY_ECU                 # name of the ECU under test in this file",
    "protection": """\
#     protection:                  # end-to-end protection, see docs/e2e.md of ecu-smoke-platform
#       MyMessage: {data_id: 0x0123, counter: MyCounter, checksum: MyChecksum}      # profile 1
#       MyOther: {profile: e2e-p05, data_id: 0x0124}""",
    "network_management": "#     network_management: []       # messages that keep the bus awake",
}
_UDS = {
    "request_id": "#   request_id: 0x7A0",
    "response_id": "#   response_id: 0x7A8",
    "functional_id": "#   functional_id: 0x7DF",
    "security": "#   security: {dll: diag/key.dll}  # stays out of Git",
}

_REST = """\
# What tests may change in the ECU
writable: {variables: [], identifiers: [], routines: []}

# Tests of a layer that need something else here, always with the reason
adjust: {}
#   COM-009: {timeout: 5min, reason: This ECU needs longer to sleep}
skip: {}
#   DIAG-009: This ECU has no security access

# IDs of codebeamer, DOORS or your documents, and where they are
references: {}
#   COM-005: [CB-4711]
# reference_links:
#   CB-*: https://alm.example.com/cb/issue/*

# An export of these requirements, to see which one has no test, and what a run must show before a
# release. See docs/release.md of ecu-smoke-platform
# requirements:
#   software: {file: requirements/software.csv, ids: CB-*}
# release: {level: full, requirements: true, approved: true, calibrated: true}""".split("\n")


def layer(name: str, tests: TestSet) -> dict[str, str]:
    """File and content. `tests`: of the layers below"""
    return {
        "set.yaml": f"""\
# A layer between the platform tests and the projects, see docs/layers.md
name: {_inline(name)}
version: 0.1.0                     # raise it with every change that a project can see
team: ""                           # who looks first when one of its tests fails
needs: {_inline(_versions(tests))}
components: {{}}
""",
        "defaults.yaml": """\
# What all projects of this layer have in common. A project can still change each value.
values: {}
adjust: {}
#   COM-008: {values: {bus_off_long: 1s}, reason: Chapter 4.2 of the network specification}
skip: {}
""",
    }
