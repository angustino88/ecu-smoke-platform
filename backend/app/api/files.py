import hashlib
import re
from pathlib import Path

from fastapi import HTTPException, Request

from app.core.config import get_settings


def safe_name(name: str) -> str:
    if not re.fullmatch(r"[\w()+,= -][\w.()+,= -]{0,150}", name):
        raise HTTPException(422, "Use a file name with letters, digits and . _ - only.")
    return name


async def receive(request: Request, target: Path) -> tuple[int, str]:
    """Writes the body to the file. Its size and its SHA-256"""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    size, digest, most = 0, hashlib.sha256(), get_settings().max_file_bytes
    try:
        with part.open("wb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > most:
                    raise HTTPException(413, f"A file can have at most {most / 1e9:g} GB.")
                digest.update(chunk)
                file.write(chunk)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return size, digest.hexdigest()
