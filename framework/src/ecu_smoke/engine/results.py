"""What a run has found. Plain data, so that it can be saved, sent and shown."""

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from ecu_smoke.engine.measure import Measurement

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
    measurements: list[Measurement] = field(default_factory=list)


@dataclass
class TestResult:
    __test__ = False

    id: str
    row: str
    title: str
    component: str
    level: str
    stage: str = ""
    verdict: str = "not run"
    reason: str = ""
    started: str = ""
    duration: float = 0.0
    steps: list[StepResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    owner: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)  # the bench when the test went wrong

    @property
    def key(self) -> str:
        return f"{self.id}[{self.row}]" if self.row else self.id


@dataclass
class StageResult:
    """The own steps of a stage. The tests that it has started are in `RunResult.tests`."""

    id: str
    verdict: str = "not run"
    reason: str = ""
    started: str = ""
    duration: float = 0.0
    attempts: int = 0
    steps: list[StepResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    row: str = ""  # as in a test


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
    environment: dict[str, str] = field(default_factory=dict)  # programs that took part
    duration: float = 0.0
    problem: str = ""  # that ended the whole run
    stages: list[StageResult] = field(default_factory=list)
    tests: list[TestResult] = field(default_factory=list)

    def counts(self, component: str | None = None) -> dict[str, int]:
        chosen = [t for t in self.tests if component in (None, t.component)]
        found = {v: sum(t.verdict == v for t in chosen) for v in VERDICTS}
        return {verdict: number for verdict, number in found.items() if number}

    @property
    def verdict(self) -> str:
        """`passed` needs at least one passed test. The counts still show what did not run."""
        counts = self.counts()
        found = set(counts) | {stage.verdict for stage in self.stages}
        if self.problem:
            return "canceled" if "canceled" in found else "error"
        order = ["failed", "error", "canceled"]
        # A stage that could not run must never look like a success.
        order += ["not set up"] if any(s.verdict == "not set up" for s in self.stages) else []
        for verdict in [*order, "passed"]:
            if verdict in found:
                return verdict
        return "not set up"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"verdict": self.verdict, "counts": self.counts()}
