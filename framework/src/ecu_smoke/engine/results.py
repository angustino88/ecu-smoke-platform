"""What a run has found. Plain data, so that it can be saved, sent and shown."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

type Verdict = Literal["passed", "failed", "error", "canceled", "not set up", "skipped", "not run"]
VERDICTS = ["passed", "failed", "error", "canceled", "not set up", "skipped", "not run"]


@dataclass
class StepResult:
    name: str
    text: str
    expected: str
    depth: int
    phase: str  # setup, steps, teardown
    verdict: str
    detail: str = ""
    start: float = 0.0  # seconds since the start of the test
    duration: float = 0.0
    log: list[str] = field(default_factory=list)


@dataclass
class TestResult:
    __test__ = False

    id: str
    row: str
    title: str
    component: str
    level: str
    verdict: str = "not run"
    reason: str = ""
    started: str = ""
    duration: float = 0.0
    steps: list[StepResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RunResult:
    project: str
    bench: str
    started: str
    build: dict[str, Any] = field(default_factory=dict)
    tests_version: str = ""
    framework: str = ""
    simulated: bool = False
    components: dict[str, str] = field(default_factory=dict)
    devices: dict[str, str] = field(default_factory=dict)
    duration: float = 0.0
    problem: str = ""  # that ended the whole run
    tests: list[TestResult] = field(default_factory=list)

    def counts(self, component: str | None = None) -> dict[str, int]:
        chosen = [t for t in self.tests if component in (None, t.component)]
        found = {v: sum(t.verdict == v for t in chosen) for v in VERDICTS}
        return {verdict: number for verdict, number in found.items() if number}

    @property
    def verdict(self) -> str:
        """`passed` needs at least one passed test. The counts still show what did not run."""
        counts = self.counts()
        if self.problem:
            return "canceled" if "canceled" in counts else "error"
        for verdict in ("failed", "error", "canceled", "passed"):
            if counts.get(verdict):
                return verdict
        return "not set up"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"verdict": self.verdict, "counts": self.counts()}
