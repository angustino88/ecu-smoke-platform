"""Python functions of a project or a layer, written as `file.py:function`.

They run only on the bench. The server reads their source to check a test, and runs nothing.
"""

import ast
import importlib.util
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from ecu_smoke.errors import SpecError

type Find = Callable[[str], Path | None]  # `Project.path` or `Project.reviewed`


def find_function(place: str, find: Find) -> tuple[Path, str]:
    file, _, name = place.rpartition(":")
    path = find(file) if file else None
    if not path or not path.is_file():
        raise SpecError(f"write file.py:function. There is no file {file or place!r}")
    return path, name


def load_function(place: str, find: Find) -> Callable[..., Any]:
    path, name = find_function(place, find)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if not spec or not spec.loader:
        raise SpecError(f"{path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(function := getattr(module, name, None)):
        raise SpecError(f"{path} has no function {name}")
    return function


def check_arguments(place: str, find: Find, given: set[str]) -> None:
    """Compares the arguments with the source. The first one is the context of the run."""
    path, name = find_function(place, find)
    known = _signature(path, path.stat().st_mtime_ns, name)
    if known is None:
        raise SpecError(f"{path.name} has no function {name}")
    names, required, any_name = known
    if unknown := given - names:
        if not any_name:
            raise SpecError(f"{place} has no argument {', '.join(sorted(unknown))}")
    if missing := required - given:
        raise SpecError(f"{place} needs {', '.join(sorted(missing))}")


@lru_cache(maxsize=256)
def _signature(path: Path, changed: int, name: str) -> tuple[set[str], set[str], bool] | None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as error:
        raise SpecError(f"{path}, line {error.lineno}: {error.msg}") from error
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            a = node.args
            places = [*a.posonlyargs, *a.args][1:]
            optional = (
                {x.arg for x in places[len(places) - len(a.defaults) :]} if a.defaults else set()
            )
            names = {x.arg for x in places} | {x.arg for x in a.kwonlyargs}
            optional |= {
                x.arg for x, d in zip(a.kwonlyargs, a.kw_defaults, strict=True) if d is not None
            }
            return names, names - optional, a.kwarg is not None
    return None
