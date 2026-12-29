"""Where everything in a project comes from. With several layers, nobody can keep that in mind."""

from typing import Any

from ecu_smoke.spec.adjust import Adjusted, adjusted, said_by
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.layers import merge, without_left_out
from ecu_smoke.spec.models import Parameter, Project, TestCase
from ecu_smoke.spec.usage import uses


def values(tests: TestSet, project: Project) -> list[dict[str, Any]]:
    """Every value that a test uses or the project gives, with its type and its history"""
    users: dict[str, list[str]] = {}
    only: dict[str, list[dict[str, Any]]] = {}
    for test in tests.tests.values():
        changed = adjusted(test, project)
        for name in uses(tests, test, before=False).values:
            users.setdefault(name, []).append(test.id)
            if name in changed.values:
                other = {"value": changed.values[name], "from": changed.givers[name]}
                only.setdefault(name, []).append({"test": test.id, **other})
    result = []
    for name in dict.fromkeys([*tests.parameters, *users, *project.values]):
        parameter = tests.parameters.get(name) or Parameter.model_validate({})
        given = project.values.get(name)
        result.append(
            {
                "name": name,
                **parameter.model_dump(exclude={"fields", "needed"}),
                "fields": fields(parameter.fields),
                "value": parameter.default if given is None else given,
                "origin": _origin(project, "values", name, given, parameter.default),
                "said": [{"from": w, "value": v} for w, v in said_by(project, "values", name)],
                "tests": users.get(name, []),
                "only": only.get(name, []),  # tests with another value
            }
        )
    return result


def used_by(tests: TestSet, test: TestCase, project: Project | None) -> list[dict[str, Any]]:
    """The values of one test, with what is adjusted only for it"""
    changed = adjusted(test, project) if project else Adjusted(test)
    result = []
    for name in uses(tests, test, before=False).values:
        parameter = tests.parameters.get(name) or Parameter.model_validate({})
        value, origin = parameter.default, "" if parameter.default is None else "default"
        if name in changed.values:
            value, origin = changed.values[name], changed.givers[name]
        elif project and project.values.get(name) is not None:
            value, origin = project.values[name], project.origin_of(f"values.{name}")
        result.append(
            {
                "name": name,
                "type": parameter.type,
                "unit": parameter.unit,
                "about": test.data.get(name) or parameter.about,
                "value": value,
                "origin": origin,
            }
        )
    return result


def _origin(project: Project, part: str, name: str, given: Any, default: Any) -> str:
    if given is None:
        return "" if default is None else "default"
    return project.origin_of(f"{part}.{name}")


def fields(given: dict[str, Parameter]) -> list[dict[str, Any]]:
    return [
        {"name": name, **p.model_dump(exclude={"fields"}), "fields": fields(p.fields)}
        for name, p in given.items()
    ]


def lists(tests: TestSet, project: Project) -> list[dict[str, Any]]:
    """Every list, with its fields and the layer of each row"""
    given: dict[str, Any] = {}
    for layer in project.stack:
        given = merge(given, layer.defaults, layer.key, {})
    below = without_left_out(given).get("lists") or {}
    users: dict[str, list[str]] = {}
    for test in tests.tests.values():
        if test.for_each:
            users.setdefault(test.for_each, []).append(test.id)
    result = []
    for name in dict.fromkeys([*tests.lists, *users, *project.lists]):
        info, rows = tests.lists.get(name), project.lists.get(name)
        whole = project.origin_of(f"lists.{name}") if rows is not None else ""
        origins = {}
        for row in rows if isinstance(rows, list) else []:
            place = f"lists.{name}.{row.get('name')}"
            changed = [v for k, v in project.origin.items() if k.startswith(f"{place}.")]
            # The layer that has given the row comes first, and then those that changed a field.
            origins[str(row.get("name"))] = list(
                dict.fromkeys([project.origin.get(place, whole), *changed])
            )
        result.append(
            {
                "name": name,
                "about": info.about if info else "",
                "fields": fields(info.fields) if info else [],
                "rows": rows if isinstance(rows, list) or rows is None else rows.model_dump(),
                "below": below.get(name),  # what the project gets without its own rows
                "origin": whole,
                "origins": origins,
                "tests": users.get(name, []),
            }
        )
    return result


def layers(tests: TestSet, project: Project) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = [
        {
            "key": layer.key,
            "name": layer.info.name,
            "version": layer.info.version,
            "team": layer.info.team,
            "needs": layer.info.needs,
            "tests": sum(
                who == layer.key for name, who in tests.layer.items() if name in tests.tests
            ),
        }
        for layer in project.stack
    ]
    own = [n for n, who in tests.layer.items() if n in tests.tests and who in ("project", "web")]
    me = {"key": "project", "name": project.title or project.project, "version": "", "team": ""}
    return [*found, me | {"needs": project.needs, "tests": len(own)}]


def changes(tests: TestSet, project: Project) -> list[dict[str, str]]:
    """What a layer above has decided about tests and blocks of a layer below"""
    found = []
    for choice in project.skip:
        found += [("skip", choice, why, who) for who, why in said_by(project, "skip", choice)]
    for choice in project.adjust:
        for who, given in said_by(project, "adjust", choice):
            what = ", ".join(
                f"{k} {', '.join(f'{a}={b}' for a, b in v.items())}" if isinstance(v, dict)
                else f"more {k}" if isinstance(v, list) else f"{k} {v}"
                for k, v in (given or {}).items() if k != "reason"
            )  # fmt: skip
            why = (given or {}).get("reason", "")
            found.append(("adjust", choice, f"{why} ({what})" if what else why, who))
    for old, new in tests.replaced.items():
        found.append(("replace", old, f"{new} runs instead", tests.layer[new]))
    for name, block in tests.blocks.items():
        if block.replaces:
            found.append(("replace", name, block.replaces, tests.layer.get(name, "")))
    return [dict(zip(("kind", "what", "reason", "by"), row, strict=True)) for row in found]
