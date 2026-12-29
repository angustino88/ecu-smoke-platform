"""Where everything in a project comes from. With several layers, nobody can keep that in mind."""

from typing import Any

from ecu_smoke.spec.adjust import Adjusted, adjusted
from ecu_smoke.spec.files import TestSet
from ecu_smoke.spec.models import Parameter, Project, TestCase
from ecu_smoke.spec.usage import uses


def _said(project: Project, part: str, name: str) -> list[dict[str, Any]]:
    """What each layer has given, from the lowest one up. The last one counts."""
    found = []
    given = [(layer.key, layer.defaults) for layer in project.stack]
    for who, data in [*given, (project.origin_of(f"{part}.{name}"), project.own)]:
        content = data.get(part)
        if isinstance(content, dict) and name in content:
            own = data is project.own
            found.append(
                {"from": "project" if own and who != "web" else who, "value": content[name]}
            )
    return found


def values(tests: TestSet, project: Project) -> list[dict[str, Any]]:
    """Every value that a test uses or the project gives, with its type and its history"""
    users: dict[str, list[str]] = {}
    for test in tests.tests.values():
        for name in uses(tests, test, before=False).values:
            users.setdefault(name, []).append(test.id)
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
                "said": _said(project, "values", name),
                "tests": users.get(name, []),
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
            who = {v for k, v in project.origin.items() if k == place or k.startswith(f"{place}.")}
            origins[str(row.get("name"))] = sorted(who) or [whole]
        result.append(
            {
                "name": name,
                "about": info.about if info else "",
                "fields": fields(info.fields) if info else [],
                "rows": rows if isinstance(rows, list) or rows is None else rows.model_dump(),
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
    for choice, reason in project.skip.items():
        found.append(("skip", choice, reason, project.origin_of(f"skip.{choice}")))
    for choice, given in project.adjust.items():
        who = project.origin_of(f"adjust.{choice}.reason")
        said = given.model_dump(exclude_unset=True, exclude={"reason"})
        what = ", ".join(
            f"{k} {', '.join(f'{a}={b}' for a, b in v.items())}" if isinstance(v, dict)
            else f"more {k}" if isinstance(v, list)
            else f"{k} {v:g} s" if k == "timeout" else f"{k} {v}"
            for k, v in said.items()
        )  # fmt: skip
        found.append(("adjust", choice, f"{given.reason} ({what})" if what else given.reason, who))
    for old, new in tests.replaced.items():
        found.append(("replace", old, f"{new} runs instead", tests.layer[new]))
    for name, block in tests.blocks.items():
        if block.replaces:
            found.append(("replace", name, block.replaces, tests.layer.get(name, "")))
    return [dict(zip(("kind", "what", "reason", "by"), row, strict=True)) for row in found]
