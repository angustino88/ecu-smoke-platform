"""Takes one run after the other from the server and starts a worker for it."""

import hashlib
import json
import logging
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path
from typing import Any

import ecu_smoke
from ecu_smoke.drivers.command import end_tree

import ecu_smoke_agent
from ecu_smoke_agent.client import Client, Offline, Refused

log = logging.getLogger(__name__)
POLL = 0.3
ALIVE = 2.0  # seconds between two messages when nothing happens
BATCH = 200
CANCEL_TIME = 60.0  # for the clean up, before the worker is ended
KEEP = 5  # assets and builds on the disk


class Agent:
    def __init__(self, client: Client, home: Path, stop: threading.Event | None = None) -> None:
        self.client = client
        self.home = home
        self.stop = stop or threading.Event()
        self.idle = False  # waits for work, so it can be stopped at once
        for name in ("runs", "assets", "builds"):
            (home / name).mkdir(parents=True, exist_ok=True)

    def info(self) -> dict[str, Any]:
        python = platform.python_version()
        return {
            "agent": ecu_smoke_agent.__version__,
            "framework": ecu_smoke.__version__,
            "system": f"{platform.system()} {platform.release()}, Python {python}",
        }

    def loop(self) -> None:
        for folder in sorted((self.home / "runs").iterdir()):
            if (folder / "payload.json").exists():
                self._after_restart(folder)
        pause = 1.0
        while not self.stop.is_set():
            try:
                self.idle = True
                try:
                    lease = self.client.lease(self.info())
                finally:
                    self.idle = False
                pause = 1.0
            except Offline as error:
                log.warning("The server does not answer: %s", error)
                self.stop.wait(pause)
                pause = min(pause * 2, 30)
                continue
            except Refused as error:  # for example, another PC is now the agent of this bench
                log.error("The server gives no work: %s", error)
                self.stop.wait(30)
                continue
            if lease and not self.stop.is_set():  # else the server gives it out again
                self.execute(lease)

    # ---- One run

    def execute(self, lease: dict[str, Any]) -> None:
        folder = self.home / "runs" / str(lease["run"])
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        run = _Run(self, folder, lease)
        log.info("Run %s has started", lease["run"])
        try:
            self._prepare(lease)
            (folder / "payload.json").write_text(json.dumps(lease), encoding="utf-8")
            run.work()
        except Offline as error:
            run.fail(f"The files could not be loaded: {error}", unsafe=False)
        except (Refused, OSError, ValueError, tarfile.TarError) as error:
            run.fail(f"The run could not start: {error}", unsafe=False)
        run.deliver()
        log.info("Run %s has ended", lease["run"])

    def _after_restart(self, folder: Path) -> None:
        lease = json.loads((folder / "payload.json").read_text("utf-8"))
        run = _Run(self, folder, lease)
        if not (folder / "outcome.json").exists():
            run.make_safe()
            run.fail("The agent was restarted during the run")
        run.deliver()

    def _prepare(self, lease: dict[str, Any]) -> None:
        """Loads the assets and the build. Both never change, so they are kept."""
        assets = self.home / "assets" / lease["snapshot"]
        if not assets.exists():
            archive = assets.with_suffix(".tar.gz")
            self.client.download(lease, "assets", archive)
            part = assets.with_name(assets.name + ".part")
            shutil.rmtree(part, ignore_errors=True)
            with tarfile.open(archive) as tar:
                tar.extractall(part, filter="data")
            part.rename(assets)
            archive.unlink()
        assets.touch()
        lease["assets"] = str(assets)
        self._tidy("assets")

        build = lease.get("build")
        if not build:
            return
        folder = self.home / "builds" / str(build["id"])
        folder.mkdir(exist_ok=True)
        values = dict(build["values"])
        for file in build["files"]:
            target = folder / Path(file["name"]).name
            if not target.exists() or _sha256(target) != file["sha256"]:
                self.client.download(lease, f"build/{file['id']}", target)
                if _sha256(target) != file["sha256"]:
                    target.unlink()
                    raise ValueError(f"{file['name']} has changed on its way")
            values[file["kind"]] = str(target)
        folder.touch()
        lease["build_values"] = values
        self._tidy("builds")

    def _tidy(self, what: str) -> None:
        folders = sorted((self.home / what).iterdir(), key=lambda p: p.stat().st_mtime)
        for old in folders[:-KEEP]:
            shutil.rmtree(old, ignore_errors=True)


class _Run:
    def __init__(self, agent: Agent, folder: Path, lease: dict[str, Any]) -> None:
        self.agent = agent
        self.client = agent.client
        self.folder = folder
        self.lease = lease
        self.sent = 0
        self._position = 0  # in events.jsonl
        self._waiting: list[dict[str, Any]] = []
        self._last = 0.0
        self._canceled_at: float | None = None
        self._gone = False  # the server no longer knows the run

    def _start(self, *options: str) -> subprocess.Popen:
        with (self.folder / "worker.log").open("ab") as output:
            return subprocess.Popen(
                [sys.executable, "-m", "ecu_smoke_agent.worker", str(self.folder), *options],
                stdout=output,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=sys.platform != "win32",
            )

    def work(self) -> None:
        worker = self._start()
        while worker.poll() is None:
            try:
                self.sync()
            except Offline as error:
                log.warning("The run goes on without the server: %s", error)
                self.agent.stop.wait(1)
            if self.agent.stop.is_set() or self._gone:
                self._control(cancel=True)
            started = self._canceled_at
            if started and time.monotonic() - started > CANCEL_TIME:
                log.error("The worker does not stop, so it is ended")
                end_tree(worker)
                worker.wait()
            time.sleep(POLL)
        if not (self.folder / "outcome.json").exists():
            tail = (self.folder / "worker.log").read_text("utf-8", "replace").strip()[-1000:]
            self.make_safe()
            self.fail(f"The test program has ended with {worker.returncode}. {tail}")

    def make_safe(self) -> None:
        worker = self._start("--safe")
        try:
            worker.wait(60)
        except subprocess.TimeoutExpired:
            end_tree(worker)

    def fail(self, reason: str, unsafe: bool = True) -> None:
        """`unsafe`: the bench has already worked, so somebody has to look at it."""
        log.error(reason)
        outcome = {"verdict": "error", "reason": reason, "unsafe": unsafe}
        (self.folder / "outcome.json").write_text(json.dumps(outcome), encoding="utf-8")

    # ---- To the server

    def _read(self) -> None:
        file = self.folder / "events.jsonl"
        if not file.exists():
            return
        with file.open("rb") as events:
            events.seek(self._position)
            for line in events:
                if not line.endswith(b"\n"):
                    break  # still being written
                self._position += len(line)
                self._waiting.append(json.loads(line))

    def sync(self) -> None:
        self._read()
        if not self._waiting and time.monotonic() - self._last < ALIVE:
            return
        try:
            reply = self.client.events(self.lease, self._waiting[:BATCH])
        except Refused as error:
            log.error("The server refuses the run: %s", error)
            self._gone = error.status in (401, 403, 404)
            self._waiting.clear()
            self._last = time.monotonic()
            return
        self._last = time.monotonic()
        self._waiting = [e for e in self._waiting if e["number"] > reply["last"]]
        self._control(reply["cancel"], reply["answers"])

    def _control(self, cancel: bool, answers: dict[str, Any] | None = None) -> None:
        if cancel and self._canceled_at is None:
            self._canceled_at = time.monotonic()
        text = json.dumps({"cancel": cancel, "answers": answers or {}})
        part = self.folder / "control.part"
        part.write_text(text, encoding="utf-8")
        try:
            part.replace(self.folder / "control.json")
        except PermissionError:
            pass  # Windows: the worker reads it right now. The next message brings it again

    def deliver(self) -> None:
        """Sends everything that is left. Waits as long as the server does not answer."""
        pause = 1.0
        while not self._gone:
            try:
                self._read()
                while self._waiting and not self._gone:
                    self._last = 0
                    self.sync()
                names = [
                    "report.html",
                    "result.json",
                    "junit.xml",
                    "measurements.csv",
                    "supply.csv",
                ]
                files = [self.folder / name for name in [*names, "run.log", "worker.log"]]
                for file in [*files, *self.folder.glob("*.blf")]:
                    if file.exists() and file.stat().st_size:
                        self._upload(file)
                outcome = json.loads((self.folder / "outcome.json").read_text("utf-8"))
                self.client.finish(self.lease, outcome)
                break
            except Refused as error:
                log.error("The server refuses the result: %s", error)
                break
            except Offline as error:
                log.warning("The result waits for the server: %s", error)
                if self.agent.stop.wait(pause):
                    return  # the next start of the agent sends it
                pause = min(pause * 2, 30)
        shutil.rmtree(self.folder, ignore_errors=True)

    def _upload(self, file: Path) -> None:
        """The result is more important than a file that is too large."""
        try:
            self.client.upload(self.lease, file)
        except Refused as error:
            if error.status in (401, 403, 404):
                raise
            log.error("The server does not take %s: %s", file.name, error)


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
