"""The tests need PostgreSQL. TEST_DATABASE_URL names a database that they may empty."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

DATA = tempfile.mkdtemp(prefix="smoke-tests-")
os.environ |= {
    "DATABASE_URL": os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://postgres:test@localhost:5432/postgres"
    ),
    "DATA_DIR": DATA,
    "DEV_LOGIN": "true",
    "COOKIE_SECURE": "false",
    "JOB_BACKEND": "inline",
    "ASSETS_REPOSITORY": f"{DATA}/repository",
}

from ecu_smoke.simulation.world import DEMO  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import get_engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402

PROJECT = {
    "project": "demo",
    "title": "Demo",
    "build": {"sw_version": "0"},
    "buses": {
        "body": {"database": "demo.dbc", "node": "BCM", "network_management": ["NM_Gateway"]}
    },
    "uds": {"bus": "body", "request_id": 0x7A0, "response_id": 0x7A8},
    "values": {"start": "800ms"},
    "writable": {"variables": ["Test_*"]},
    "layers": ["../../customers/oem-a"],
    "requirements": {"own": {"file": "requirements.csv", "ids": "SWR-*"}},
}
CUSTOMER = {
    "set.yaml": """
name: OEM A
version: 2.0.0
team: Team OEM A
needs: {platform: ">=1,<2"}
components: {OEMA: Requirements of OEM A}
""",
    "defaults.yaml": """
values: {start: 900ms, pause: 2ms}
references: {BASE-001: [CB-1]}
reference_links: {CB-*: "https://alm.example.com/*"}
""",
}
BENCH = {
    "bench": "sim",
    "simulation": "demo",
    "buses": {"body": {"interface": "virtual", "channel": "server-tests"}},
    "devices": {
        "trace32": {"driver": "simulated-debugger"},
        "dp832": {"driver": "scpi-power", "profile": "rigol-dp832", "address": "simulated"},
    },
    "rails": {
        "KL30": {
            "device": "dp832",
            "channel": 1,
            "voltage": 13.5,
            "current": 3,
            "max_voltage": 16,
        }
    },
}
TESTS = """
parameters:
  start: {type: time, about: Longest time from power on, max: 5}
  pause: {type: time, default: 1ms}
tests:
  - id: BASE-001
    title: The ECU starts
    level: smoke
    steps:
      - can.restbus: start
      - power.cycle:
      - can.expect: {message: BodyStatus, within: "${start}", since: power_on}
      - uds.read: {did: 0xF195, text_equals: "${build.sw_version}"}
"""


@pytest.fixture(scope="session", autouse=True)
def repository():
    root = Path(DATA, "repository")
    for folder in (
        "platform",
        "customers/oem-a",
        "projects/demo",
        "projects/broken",
        "benches",
    ):
        (root / folder).mkdir(parents=True)
    (root / "platform/set.yaml").write_text(
        "name: P\nversion: 1.0.0\nteam: Base team\ncomponents: {BASE: Base}\ngate: BASE\n"
    )
    for name, text in CUSTOMER.items():
        (root / "customers/oem-a" / name).write_text(text)
    (root / "platform/base.yaml").write_text(TESTS)
    (root / "projects/demo/project.yaml").write_text(yaml.safe_dump(PROJECT))
    (root / "projects/demo/requirements.csv").write_text(
        "ID,Title,ASIL\nSWR-1,The lamp is on,B\nSWR-2,The door is closed,QM\n"
    )
    shutil.copy(DEMO / "demo.dbc", root / "projects/demo/demo.dbc")
    (root / "projects/broken/project.yaml").write_text("project: x\nvaluess: {}\n")
    (root / "benches/sim.yaml").write_text(yaml.safe_dump(BENCH))
    small = {"bench": "small", "buses": BENCH["buses"]}
    (root / "benches/small.yaml").write_text(yaml.safe_dump(small))

    def git(*arguments):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", *identity, *arguments], cwd=root, check=True, capture_output=True)

    git("init", "-b", "main")
    git("add", "-A")
    git("commit", "-m", "First")
    yield root
    shutil.rmtree(DATA, ignore_errors=True)


@pytest.fixture
def database():
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    yield session_scope


class Person:
    def __init__(self, name: str, role: str) -> None:
        self.http = TestClient(app)
        self.call("POST", "/auth/dev", name=name, role=role)

    def call(self, method: str, path: str, status: int = 200, **body):
        response = self.http.request(method, f"/api/v1{path}", json=body or None)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def get(self, path: str, status: int = 200):
        return self.call("GET", path, status)


@pytest.fixture
def admin(database):
    person = Person("Ada", "admin")
    person.call("POST", "/admin/assets")
    return person


@pytest.fixture
def tester(admin):
    return Person("Tim", "tester")


@pytest.fixture
def viewer(admin):
    return Person("Vera", "viewer")


SMOKE = {
    "variables": {"pause": "1ms"},
    "stages": [{"name": "Smoke", "steps": [{"wait": "${var.pause}"}, {"suite.run": "smoke"}]}],
}


@pytest.fixture
def pipeline(tester):
    return tester.call("PUT", "/projects/demo/pipelines/Smoke", content=SMOKE)["id"]


def upload(person: Person, version: str = "1.4.2", project: str = "demo") -> dict:
    build = person.call("POST", "/builds", project=project, version=version)
    path = f"/api/v1/builds/{build['id']}/files/app.hex?kind=hex"
    assert person.http.put(path, content=b":00000001FF\n").status_code == 200
    return person.call("POST", f"/builds/{build['id']}/complete")
