"""Software build packages. The tool never compiles: people upload what their own build has made."""

import shutil
from pathlib import Path

from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Build


def folder(build_id: int) -> Path:
    return get_settings().data_dir / "builds" / str(build_id)


def names_file(build_id: int) -> Path:
    return folder(build_id) / ".variables"


def index(s: Session, build_id: int) -> None:
    """Writes a list with the names of all variables of the ELF file, for the editor."""
    build = s.get(Build, build_id)
    if not build or not build.complete or build.variables is not None:
        return
    names: set[str] = set()
    for file in build.files:
        if file.kind == "elf":
            names |= variables(folder(build_id) / file.name)
    names_file(build_id).write_text("\n".join(sorted(names, key=str.lower)), encoding="utf-8")
    build.variables = len(names)


def variables(path: Path) -> set[str]:
    try:
        with path.open("rb") as file:
            table = ELFFile(file).get_section_by_name(".symtab")
            if not table:
                return set()
            return {
                symbol.name
                for symbol in table.iter_symbols()
                if symbol["st_info"]["type"] == "STT_OBJECT" and symbol.name
            }
    except ELFError, OSError, ValueError, KeyError:
        return set()  # not an ELF file. The upload still counts, only the search has no names


def search(build_id: int, text: str, limit: int = 50) -> list[str]:
    file = names_file(build_id)
    if not file.exists():
        return []
    wanted = text.lower()
    names = file.read_text("utf-8").splitlines()
    return [name for name in names if wanted in name.lower()][:limit]


def remove(s: Session, build: Build) -> None:
    s.delete(build)
    s.commit()
    shutil.rmtree(folder(build.id), ignore_errors=True)
