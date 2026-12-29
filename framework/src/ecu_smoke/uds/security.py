"""Keys for security access, from a Python function or from the DLL of the ECU supplier."""

import ctypes
import importlib.util
from pathlib import Path

from ecu_smoke.errors import BenchError, SpecError
from ecu_smoke.spec.models import Security


def calculate_key(config: Security | None, folder: Path, seed: bytes, level: int) -> bytes:
    if not config:
        raise SpecError("the project has no `security` below `uds`")
    if config.python:
        return _python(config.python, folder, seed, level)
    return _dll(folder / str(config.dll), seed, level)


def _python(place: str, folder: Path, seed: bytes, level: int) -> bytes:
    file, _, name = place.rpartition(":")
    path = folder / file
    if not file or not path.is_file():
        raise SpecError(f"security: write file.py:function. There is no file {path}")
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if not spec or not spec.loader:
        raise SpecError(f"security: {path} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    function = getattr(module, name, None)
    if not function:
        raise SpecError(f"security: {path} has no function {name}")
    return bytes(function(seed, level))


def _dll(path: Path, seed: bytes, level: int) -> bytes:
    """GenerateKeyEx, or GenerateKeyExOpt with its additional options, as Vector tools use them."""
    try:
        library = ctypes.CDLL(str(path))
    except OSError as error:
        raise BenchError(
            f"cannot load {path}: {error}. A 32-bit DLL does not work with 64-bit Python. "
            f"Ask the supplier for a 64-bit one"
        ) from error
    key, size = ctypes.create_string_buffer(256), ctypes.c_uint(0)
    before = [seed, ctypes.c_uint(len(seed)), ctypes.c_uint(level), b""]
    after = [key, ctypes.c_uint(256), ctypes.byref(size)]
    if hasattr(library, "GenerateKeyEx"):
        result = library.GenerateKeyEx(*before, *after)
    elif hasattr(library, "GenerateKeyExOpt"):
        result = library.GenerateKeyExOpt(*before, b"", *after)
    else:
        raise BenchError(f"{path} has neither GenerateKeyEx nor GenerateKeyExOpt")
    if result:
        raise BenchError(f"{path.name} has refused the seed with result {result}")
    return key.raw[: size.value]
