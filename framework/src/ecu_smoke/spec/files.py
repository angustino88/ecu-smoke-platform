"""Reads YAML files and says exactly where something is wrong."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.adjust import chosen
from ecu_smoke.spec.layers import (
    check_needs,
    fits,
    folders_of,
    merge,
    shareable,
    without_left_out,
)
from ecu_smoke.spec.models import (
    BenchConfig,
    Block,
    Layer,
    Parameter,
    Project,
    Rows,
    SetInfo,
    TestCase,
    TestFile,
    giver,
)
from ecu_smoke.spec.parameters import check_data

NO_VERSION = "0.0.0"  # of a folder without set.yaml
RESERVED = ("project", "web", "framework")  # words that say where something is from


class _Loader(yaml.SafeLoader):
    """Refuses a key that is there twice, which YAML otherwise accepts silently."""


def _mapping(loader: _Loader, node: yaml.MappingNode) -> dict:
    seen = set()
    for key, _ in node.value:
        name = loader.construct_object(key)
        if isinstance(name, bool):
            raise SpecError(
                f"line {key.start_mark.line + 1}: YAML reads {key.value!r} as yes or no. "
                f"Use another word, or put it in quotes"
            )
        if name in seen:
            raise SpecError(f"line {key.start_mark.line + 1}: {name!r} is there twice")
        seen.add(name)
    return loader.construct_mapping(node, deep=True)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def parse_yaml(text: str) -> Any:
    """For text that does not come from a file"""
    try:
        return yaml.load(text, _Loader)
    except yaml.YAMLError as error:
        raise SpecError(str(error)) from error


def parse[M: BaseModel](model: type[M], text: str) -> M:
    try:
        return model.model_validate(parse_yaml(text) or {})
    except ValidationError as error:
        raise SpecError(problems(error)) from error


def read_yaml(path: Path) -> Any:
    try:
        return yaml.load(path.read_text(encoding="utf-8"), _Loader)
    except FileNotFoundError as error:
        raise SpecError(f"{path}: this file does not exist") from error
    except SpecError as error:
        raise SpecError(f"{path}: {error}") from error
    except yaml.YAMLError as error:
        raise SpecError(f"{path}: {error}") from error


def problems(error: ValidationError, origin: Mapping[str, str] | None = None) -> str:
    """`origin`: which layer has given a value, so that people look into the right file"""
    lines = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        who = giver(origin or {}, place) or "project"
        lines.append(
            (f"{place}: {message}" if place else message)
            + (f" (from layer {who})" if who not in ("project", "web") else "")
        )
    return "; ".join(lines)


def load[M: BaseModel](model: type[M], path: Path) -> M:
    try:
        return model.model_validate(read_yaml(path) or {})
    except ValidationError as error:
        raise SpecError(f"{path}: {problems(error)}") from error


OVERLAY = {"title", "values", "lists", "skip", "adjust", "references"}
"""What people can write on the web page. Everything else needs a review in Git."""


def load_layer(folder: Path) -> Layer:
    if not folder.is_dir():
        raise SpecError(f"{folder}: this folder does not exist")
    file, defaults = folder / "set.yaml", folder / "defaults.yaml"
    unnamed = SetInfo.model_validate({"name": folder.name, "version": NO_VERSION})
    info = load(SetInfo, file) if file.exists() else unnamed
    layer = Layer(folder.name, folder, info, _mapping_of(defaults) if defaults.exists() else {})
    if wrong := set(layer.defaults) - shareable():
        raise SpecError(f"{defaults}: {', '.join(sorted(wrong))} can only be in a project")
    return layer


def _mapping_of(path: Path) -> dict[str, Any]:
    content = read_yaml(path) or {}
    if not isinstance(content, dict):
        raise SpecError(f"{path}: expected names with their values")
    return content


def load_project(
    path: Path, overlay: dict[str, Any] | None = None, folders: Iterable[Path] = ()
) -> Project:
    """The project with everything that it takes from its layers.

    `overlay`: what people have typed in on the web page. It replaces these parts of the file.
    `folders`: layers below those that the project names, such as the platform tests.
    """
    own, web = _mapping_of(path), overlay or {}
    if wrong := set(web) - OVERLAY:
        raise SpecError(f"{', '.join(sorted(wrong))} can only be changed in the file")
    stack = [load_layer(folder) for folder in folders_of(own, path, folders)]
    keys = [layer.key for layer in stack]
    if wrong := {key for key in keys if keys.count(key) > 1 or key in RESERVED}:
        raise SpecError(f"{path}: rename the folder of the layer {', '.join(sorted(wrong))}")
    data: dict[str, Any] = {}
    origin: dict[str, str] = {}
    for layer in stack:
        data = merge(data, layer.defaults, layer.key, origin)
    data = merge(data, {k: v for k, v in own.items() if k not in web}, "project", origin)
    data = without_left_out(merge(data, web, "web", origin))
    _leave_out_unfinished(data, own)
    try:
        project = Project.model_validate(data)
    except ValidationError as error:
        raise SpecError(f"{path.name if web else path}: {problems(error, origin)}") from error
    project.folder, project.stack, project.origin = path.resolve().parent, stack, origin
    project.own = own | web
    for layer in stack:
        check_needs(layer.info.name, layer.info.needs, stack)
    check_needs(f"project {project.project}", project.needs, stack)
    return project


def _leave_out_unfinished(data: dict[str, Any], own: dict[str, Any]) -> None:
    """A customer knows the database of a bus, but not the name of the ECU in it. Until the project
    adds that, there is no bus, and its tests are "not set up"."""
    buses, mine = data.get("buses"), own.get("buses") or {}
    if isinstance(buses, dict) and isinstance(mine, dict):
        data["buses"] = {
            name: bus
            for name, bus in buses.items()
            if name in mine or not isinstance(bus, dict) or "node" in bus
        }
    uds = data.get("uds")
    if "uds" not in own and isinstance(uds, dict) and "request_id" not in uds:
        del data["uds"]


def load_bench(path: Path) -> BenchConfig:
    bench = load(BenchConfig, path)
    bench.folder = path.resolve().parent
    return bench


@dataclass
class TestSet:
    """All tests of one or more layers, and those of a project."""

    __test__ = False

    layers: list[Layer] = field(default_factory=list)
    parameters: dict[str, Parameter] = field(default_factory=dict)
    lists: dict[str, Rows] = field(default_factory=dict)
    tests: dict[str, TestCase] = field(default_factory=dict)
    blocks: dict[str, Block] = field(default_factory=dict)
    source: dict[str, Path] = field(default_factory=dict)
    layer: dict[str, str] = field(default_factory=dict)  # of each test and block
    before: dict[str, list] = field(default_factory=dict)
    replaced: dict[str, str] = field(default_factory=dict)  # test, and the one that runs instead

    def add_layer(self, layer: Layer) -> None:
        self.layers.append(layer)
        self.add_folder(layer.folder, layer.key)

    def add_folder(self, folder: Path, who: str) -> None:
        for path in sorted(folder.rglob("*.yaml")):
            if path.parent == folder and path.name in ("set.yaml", "defaults.yaml"):
                continue
            if "pipelines" not in path.relative_to(folder).parts:
                self.add(load(TestFile, path), path, who)

    def add(self, content: TestFile, path: Path, who: str) -> None:
        for name, parameter in content.parameters.items():
            self._new(name, path, self.parameters, "values.")
            self.parameters[name] = parameter
        for name, rows in content.lists.items():
            self._list(name, rows, path)
        for name, block in content.blocks.items():
            self._block(name, block, path, who)
        for test in content.tests:
            self._new(test.id, path, self.tests)
            self.tests[test.id], self.layer[test.id] = test, who
            self.before[test.id] = self.start if test.before_each else []
            if test.replaces:
                self.replaced[test.replaces] = test.id

    def _new(self, name: str, path: Path, known: dict, prefix: str = "") -> None:
        if name in known:
            raise SpecError(f"{path}: {name} is already in {self.source[prefix + name]}")
        self.source[prefix + name] = path

    def _list(self, name: str, rows: Rows, path: Path) -> None:
        """A layer above can add fields to a list, for its own tests."""
        known = self.lists.get(name, Rows())
        for field_name in rows.fields:
            self._new(field_name, path, known.fields, f"lists.{name}.")
        about = known.about or rows.about
        self.lists[name] = Rows(about=about, fields=known.fields | rows.fields)

    def _block(self, name: str, block: Block, path: Path, who: str) -> None:
        old = self.blocks.get(name)
        if block.replaces and (not old or self.layer[name] == who):
            raise SpecError(f"{path}: {name} replaces nothing, because no layer below has it")
        if old and not block.replaces:
            raise SpecError(
                f"{path}: {name} is already in {self.source[name]}. "
                f"To replace it, give the reason in `replaces`"
            )
        if old:
            self.blocks[f"{name}@{self.layer[name]}"] = old
        self.blocks[name], self.layer[name], self.source[name] = block, who, path

    @property
    def info(self) -> list[SetInfo]:
        return [layer.info for layer in self.layers if layer.info.version != NO_VERSION]

    @property
    def gates(self) -> set[str]:
        return {info.gate for info in self.info if info.gate}

    @property
    def start(self) -> list:
        """What runs before a test: from the uppermost layer that says something about it"""
        said = [i for i in self.info if "before_each" in i.model_fields_set]
        return said[-1].before_each if said else []

    def team(self, name: str) -> str:
        """Who keeps the layer of a test"""
        return next((x.info.team for x in self.layers if x.key == self.layer.get(name)), "")


def load_tests(source: Project | Iterable[Path], more: TestFile | None = None) -> TestSet:
    """The tests of all layers, then the folder `tests` of the project, then `more` from the web."""
    result = TestSet()
    project = source if isinstance(source, Project) else None
    for layer in project.stack if project else [load_layer(f) for f in source]:  # type: ignore
        result.add_layer(layer)
    if project:
        wanted, versions = project.platform_tests, [info.version for info in result.info]
        if wanted and versions and not any(fits(version, wanted) for version in versions):
            raise SpecError(
                f"project {project.project} wants version {wanted} of the tests, "
                f"but the folder has {', '.join(versions)}"
            )
        if (own := project.folder / "tests").is_dir():
            result.add_folder(own, "project")
    if more:
        result.add(more, Path("web"), "web")
    for old, new in result.replaced.items():
        if old not in result.tests:
            raise SpecError(f"{new}: there is no test {old} that it could replace")
    if project:
        for part in ("skip", "adjust", "references"):
            for choice in getattr(project, part):
                if not any(chosen(choice.partition("[")[0], name) for name in result.tests):
                    raise SpecError(f"{part}: there is no test {choice}")
        if wrong := check_data(result.parameters, result.lists, project):
            raise SpecError("; ".join(wrong))
    return result
