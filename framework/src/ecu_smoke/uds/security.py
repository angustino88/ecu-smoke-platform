"""Keys for security access, from a Python function or from the DLL of the ECU supplier."""

import ctypes
from pathlib import Path

from ecu_smoke.errors import BenchError, SpecError
from ecu_smoke.spec.functions import Find, load_function
from ecu_smoke.spec.models import Security


def calculate_key(config: Security | None, find: Find, seed: bytes, level: int) -> bytes:
    if not config:
        raise SpecError("the project has no `security` below `uds`")
    if not config.python:
        return _dll(find(str(config.dll)) or Path(str(config.dll)), seed, level)
    try:
        return bytes(load_function(config.python, find)(seed, level))
    except SpecError as error:
        raise SpecError(f"security: {error}") from error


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
