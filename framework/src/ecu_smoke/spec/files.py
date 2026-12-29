"""Reads YAML files and says exactly where something is wrong."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from ecu_smoke.errors import SpecError
from ecu_smoke.spec.models import BenchConfig, Block, Project, SetInfo, TestCase, TestFile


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


def problems(error: ValidationError) -> str:
    lines = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        lines.append(f"{place}: {message}" if place else message)
    return "; ".join(lines)


def load[M: BaseModel](model: type[M], path: Path) -> M:
    try:
        return model.model_validate(read_yaml(path) or {})
    except ValidationError as error:
        raise SpecError(f"{path}: {problems(error)}") from error


OVERLAY = {"title", "values", "lists", "skip"}


def load_project(path: Path, overlay: dict[str, Any] | None = None) -> Project:
    """`overlay`: what people have typed in on the web page. It replaces these parts of the file."""
    if overlay:
        if wrong := set(overlay) - OVERLAY:
            raise SpecError(f"{', '.join(sorted(wrong))} can only be changed in the file")
        try:
            project = Project.model_validate((read_yaml(path) or {}) | overlay)
        except ValidationError as error:
            raise SpecError(f"{path.name}: {problems(error)}") from error
    else:
        project = load(Project, path)
    project.folder = path.resolve().parent
    return project


def load_bench(path: Path) -> BenchConfig:
    bench = load(BenchConfig, path)
    bench.folder = path.resolve().parent
    return bench


@dataclass
class TestSet:
    """All tests of one or more folders."""

    __test__ = False

    info: list[SetInfo] = field(default_factory=list)
    tests: dict[str, TestCase] = field(default_factory=dict)
    blocks: dict[str, Block] = field(default_factory=dict)
    source: dict[str, Path] = field(default_factory=dict)
    before: dict[str, list] = field(default_factory=dict)

    def add_folder(self, folder: Path) -> None:
        if not folder.is_dir():
            raise SpecError(f"{folder}: this folder does not exist")
        info_file = folder / "set.yaml"
        info = load(SetInfo, info_file) if info_file.exists() else None
        if info:
            self.info.append(info)
        for path in sorted(folder.rglob("*.yaml")):
            if path == info_file:
                continue
            self.add(load(TestFile, path), path, info)

    def add(self, content: TestFile, path: Path, info: SetInfo | None = None) -> None:
        for name, block in content.blocks.items():
            self._new(name, path, self.blocks)
            self.blocks[name] = block
        for test in content.tests:
            self._new(test.id, path, self.tests)
            self.tests[test.id] = test
            self.before[test.id] = info.before_each if info and test.before_each else []

    def _new(self, name: str, path: Path, known: dict) -> None:
        if name in known:
            raise SpecError(f"{path}: {name} is already in {self.source[name]}")
        self.source[name] = path

    @property
    def gates(self) -> set[str]:
        return {info.gate for info in self.info if info.gate}

    @property
    def before_all(self) -> list:
        """For tests of a project: they start like those of the platform."""
        return next((info.before_each for info in self.info if info.before_each), [])


def load_tests(
    folders: list[Path], project: Project | None = None, more: TestFile | None = None
) -> TestSet:
    """The platform tests, then the folder `tests` of the project, then `more` from the web."""
    result = TestSet()
    for folder in folders:
        result.add_folder(folder)
    wanted = project.platform_tests if project else None
    versions = {info.version for info in result.info}
    if project and wanted and versions and wanted not in versions:
        raise SpecError(
            f"project {project.project} wants version {wanted} of the tests, "
            f"but the folder has {', '.join(sorted(versions))}"
        )
    own = project.path("tests") if project else None
    known = set(result.tests)
    if own and own.is_dir():
        result.add_folder(own)
    if more:
        result.add(more, Path("web"))
    if project:
        for name in set(result.tests) - known:
            if result.tests[name].before_each:
                result.before[name] = result.before_all
    if project:
        unknown = set(project.skip) - set(result.tests)
        if unknown:
            raise SpecError(f"skip: there is no test {', '.join(sorted(unknown))}")
    return result
