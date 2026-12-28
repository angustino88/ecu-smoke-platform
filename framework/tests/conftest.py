from pathlib import Path

import pytest
import yaml

from ecu_smoke.bench import Bench
from ecu_smoke.engine.plan import Planner
from ecu_smoke.engine.runner import Runner
from ecu_smoke.simulation.world import DEMO
from ecu_smoke.spec.files import load_bench, load_project, load_tests

PROJECT = {
    "project": "demo",
    "build": {"sw_version": "1.4.2"},
    "buses": {
        "body": {
            "database": str(DEMO / "demo.dbc"),
            "node": "BCM",
            "protection": {
                "VehicleSpeed": {
                    "data_id": 0x0456,
                    "counter": "VehicleSpeed_Counter",
                    "checksum": "VehicleSpeed_CRC",
                }
            },
            "network_management": ["NM_Gateway"],
        }
    },
    "uds": {"bus": "body", "request_id": "0x7A0", "response_id": "0x7A8"},
    "values": {"start": "800ms"},
    "writable": {"variables": ["Test_*"]},
}
BENCH = {
    "bench": "simulation",
    "simulation": "demo",
    "buses": {"body": {"interface": "virtual", "channel": "tests"}},
    "devices": {
        "trace32": {"driver": "simulated-debugger"},
        "dp832": {"driver": "scpi-power", "profile": "rigol-dp832", "address": "simulated"},
        "relays": {
            "driver": "serial-relay",
            "port": "simulated",
            "lines": {
                "CANH_CANL_SHORT": {"activate": "A0 01 01 A2", "release": "A0 01 00 A1"},
                "WAKEUP": {"activate": "A0 02 01 A3", "release": "A0 02 00 A2"},
            },
        },
    },
    "rails": {
        "KL30": {
            "device": "dp832",
            "channel": 1,
            "voltage": 13.5,
            "current": 3,
            "min_voltage": 6,
            "max_voltage": 16,
        }
    },
}


class Files:
    """Writes test files and plans or runs them on the simulated bench."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        (folder / "suite").mkdir()
        self.project_data = yaml.safe_load(yaml.safe_dump(PROJECT))
        self.bench_data = yaml.safe_load(yaml.safe_dump(BENCH))

    def tests(self, text: str, name: str = "tests.yaml") -> None:
        (self.folder / "suite" / name).write_text(text, encoding="utf-8")

    def load(self):
        (self.folder / "project.yaml").write_text(yaml.safe_dump(self.project_data))
        (self.folder / "bench.yaml").write_text(yaml.safe_dump(self.bench_data))
        project = load_project(self.folder / "project.yaml")
        return (
            project,
            load_bench(self.folder / "bench.yaml"),
            load_tests([self.folder / "suite"], project),
        )

    def plan(self, **options):
        project, bench, tests = self.load()
        return Planner(tests, project).plan(bench, **options)

    def run(self, cancel=None, listener=None, output=None):
        project, config, tests = self.load()
        planned = Planner(tests, project).plan(config)
        self.bench = Bench(config, project, output)
        return Runner(self.bench, tests, None, cancel, listener).run(planned)


@pytest.fixture
def files(tmp_path):
    return Files(tmp_path)
