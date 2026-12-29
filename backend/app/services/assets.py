"""Tests, projects and benches from the assets repository. Every run names its commit."""

import base64
import logging
import os
import shutil
import subprocess
import tarfile
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from ecu_smoke.can.database import Database, load_databases
from ecu_smoke.engine.plan import Planner, capabilities
from ecu_smoke.errors import SmokeError
from ecu_smoke.spec.files import load_bench, load_layer, load_project, load_tests
from ecu_smoke.spec.models import BenchConfig, Project, SetInfo, TestFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Bench, Snapshot, utcnow
from app.services.errors import NotFound, ServiceError

log = logging.getLogger(__name__)
PLATFORM = "platform"  # folder of the lowest layer, which every project has


def folder() -> Path:
    path = get_settings().data_dir / "assets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _git(*arguments: str, cwd: Path | None = None) -> str:
    settings = get_settings()
    environment = os.environ | {"GIT_TERMINAL_PROMPT": "0"}
    if settings.assets_token:
        # In the environment, because every program can see the arguments of a command
        key = base64.b64encode(f"x-access-token:{settings.assets_token}".encode()).decode()
        environment |= {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {key}",
        }
    done = subprocess.run(
        ["git", *arguments], cwd=cwd, env=environment, capture_output=True, text=True, timeout=300
    )
    if done.returncode:
        raise ServiceError(f"Git: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


def sync(s: Session) -> Snapshot:
    """Loads the newest commit of the branch."""
    settings = get_settings()
    if not settings.assets_repository:
        raise ServiceError("ASSETS_REPOSITORY is not set")
    with tempfile.TemporaryDirectory(dir=folder()) as temporary:
        clone = Path(temporary, "clone")
        _git(
            "clone",
            "--depth=1",
            f"--branch={settings.assets_branch}",
            "--",
            settings.assets_repository,
            str(clone),
        )
        commit = _git("rev-parse", "HEAD", cwd=clone)
        snapshot = s.get(Snapshot, commit)
        archive, target = folder() / f"{commit}.tar.gz", folder() / commit
        if not (archive.exists() and target.exists()):
            new = Path(temporary, "archive.tar.gz")
            _git("archive", "--format=tar.gz", f"--output={new}", "HEAD", cwd=clone)
            extracted = Path(temporary, "extracted")
            with tarfile.open(new) as tar:
                tar.extractall(extracted, filter="data")
            shutil.rmtree(target, ignore_errors=True)
            extracted.rename(target)
            new.rename(archive)
        if snapshot is None:
            message = _git("log", "-1", "--format=%s", cwd=clone)
            snapshot = Snapshot(id=commit, message=message, content={})
            s.add(snapshot)
        snapshot.content = _content(target)  # a newer server can read more from the same commit
        snapshot.synced_at = utcnow()
        for bench in snapshot.content["benches"]:
            if not s.get(Bench, bench):
                s.add(Bench(name=bench))
    s.commit()
    return snapshot


def _content(root: Path) -> dict[str, Any]:
    """What is in the commit. A broken file is reported and does not stop the others."""
    problems, projects, benches = [], {}, {}
    for path in sorted((root / "projects").glob("*/project.yaml")):
        try:
            project = load_project(path, folders=[root / PLATFORM])
            layers = [_layer(layer.key, layer.info) for layer in project.stack]
            names = {k: v for layer in project.stack for k, v in layer.info.components.items()}
            title = project.title or project.project
            projects[path.parent.name] = {"title": title, "layers": layers, "components": names}
        except SmokeError as error:
            problems.append(str(error).replace(f"{root}/", ""))
    for path in sorted((root / "benches").glob("*.yaml")):
        try:
            bench = load_bench(path)
            benches[bench.bench] = {
                "title": bench.title,
                "file": path.name,
                "simulated": bench.simulation is not None,
                "capabilities": sorted(capabilities(bench)),
            }
        except SmokeError as error:
            problems.append(str(error).replace(f"{root}/", ""))
    platform = {"version": None, "components": None}
    try:
        info = load_layer(root / PLATFORM).info
        platform = {"version": info.version, "components": info.components}
    except SmokeError as error:
        problems.append(str(error).replace(f"{root}/", ""))
    return {
        "projects": projects,
        "benches": benches,
        "platform": platform,
        "problems": list(dict.fromkeys(problems)),
    }


def _layer(key: str, info: SetInfo) -> dict[str, str]:
    return {"key": key, "name": info.name, "version": info.version, "team": info.team}


def current(s: Session) -> Snapshot:
    snapshot = s.scalar(select(Snapshot).order_by(Snapshot.synced_at.desc()).limit(1))
    if not snapshot:
        raise NotFound("No assets yet. An administrator has to load them on the page Settings.")
    return snapshot


def project_file(snapshot: Snapshot, project: str) -> Path:
    if project not in snapshot.content["projects"]:
        raise NotFound(f"There is no project {project}.")
    return folder() / snapshot.id / "projects" / project / "project.yaml"


@lru_cache(maxsize=16)
def _databases(path: Path) -> dict[str, Database]:
    """Large files take seconds. The data of the web page never changes them."""
    return load_databases(load_project(path, folders=[path.parents[2] / PLATFORM]))


def planner(
    snapshot: Snapshot,
    project: str,
    data: dict[str, Any] | None,
    tests: dict[str, Any] | None,
    build: dict[str, Any] | None = None,
) -> Planner:
    path = project_file(snapshot, project)
    loaded: Project = load_project(path, data, [folder() / snapshot.id / PLATFORM])
    more = TestFile.model_validate(tests) if tests else None
    found = load_tests(loaded, more)
    return Planner(found, loaded, build, _databases(path))


def bench_config(snapshot: Snapshot, name: str) -> BenchConfig:
    bench = snapshot.content["benches"].get(name)
    if not bench:
        raise NotFound(f"There is no bench {name}.")
    return load_bench(folder() / snapshot.id / "benches" / bench["file"])
