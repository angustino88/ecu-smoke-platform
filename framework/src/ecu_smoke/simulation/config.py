"""The file of a simulated ECU.

It describes how the ECU behaves. What a project expects from it is in the project file, so a wrong
value in one of the two makes a test fail, as with a real ECU.
"""

from typing import Any, Literal

from pydantic import Field, model_validator

from ecu_smoke.spec.models import Model, OwnProfile, ProjectBus
from ecu_smoke.spec.types import CanId, Did, Dtc, Duration, HexBytes


class Wiring(Model):
    """What the names of the bench file mean for the simulated ECU"""

    supply_rail: str = "KL30"
    short_line: str = "CANH_CANL_SHORT"
    wake_line: str = "WAKEUP"


class Received(Model):
    signal: str
    variable: str
    timeout: Duration
    first_timeout: Duration
    substitute: float
    invalid_raw: int | None = None
    max_delta_counter: int = Field(3, ge=1, description="How far the counter may go at once")
    dtc: Dtc | None = None


class Sent(Model):
    signal: str
    variable: str


class Pin(Model):
    """A pin of the ECU, with the name of its line in the bench file. Either the ECU reads it into
    `input`, or it follows the variable `output`."""

    input: str | None = None
    output: str | None = None
    factor: float = Field(1.0, description="Of an analog pin: variable = V * factor")
    frequency: float = Field(0.0, description="Hz, of an output whose variable is its duty cycle")
    frequency_input: str | None = Field(None, description="Variable with the measured frequency")

    @model_validator(mode="after")
    def _one(self) -> Pin:
        if (self.input is None) == (self.output is None):
            raise ValueError("needs either input or output")
        return self


class Identifier(Model):
    data: HexBytes | None = None
    text: str | None = None
    variable: str | None = None
    writable: bool = False
    level: int = Field(0, description="Security level for writing")

    @property
    def content(self) -> bytes:
        return self.data if self.data is not None else (self.text or "").encode()


class Monitor(Model):
    """A fault monitor. It fails while `variable` is above, or below, its limit."""

    dtc: Dtc
    variable: str | None = Field(None, description="Empty: another part of the ECU reports it")
    above: float | None = None
    below: float | None = None
    debounce: Duration = Field("100ms", validate_default=True)
    confirm: int = 1
    heal: int = 3
    age: int = 3
    priority: int = Field(10, description="1 is the most important")
    freeze_frame: list[Did] = []
    reaction: str | None = Field(None, description="Variable that is 1 while the fault is there")
    state: str | None = Field(None, description="Variable that is 1 while it finds the fault")
    needs_voltage: float = Field(0.0, description="Below it the monitor does not run")


class Routine(Model):
    result: HexBytes
    duration: Duration = Field("0ms", validate_default=True)


class EcuConfig(Model):
    name: str
    bus: str = "body"
    network: ProjectBus
    e2e_profiles: dict[str, OwnProfile] = {}
    wiring: Wiring = Wiring()
    request_id: CanId
    response_id: CanId
    functional_id: CanId
    start_time: Duration = Field("150ms", validate_default=True)
    current: float = 0.21
    sleep_current: float = 0.002
    p2: Duration = Field("50ms", validate_default=True)
    s3: Duration = Field("5s", validate_default=True)
    sleep_after: Duration = Field("500ms", validate_default=True)
    bus_off_short: Duration = Field("50ms", validate_default=True)
    bus_off_long: Duration = Field("300ms", validate_default=True)
    bus_off_count: int = 5
    bus_off_dtc: Dtc | None = None
    memory_size: int = 3
    key: int = Field(0x5A, description="The key is the seed XOR this byte")
    attempts: int = 3
    lock_time: Duration = Field("1s", validate_default=True)
    variables: dict[str, float] = {}
    received: dict[str, Received] = {}
    sent: dict[str, list[Sent]] = {}
    pins: dict[str, Pin] = {}
    identifiers: dict[Did, Identifier] = {}
    monitors: list[Monitor] = []
    routines: dict[Did, Routine] = {}
    outputs: dict[Did, str] = Field({}, description="Outputs for 0x2F: identifier and variable")


type Defect = Literal[
    "slow-cycle", "wrong-checksum", "ignores-timeout", "accepts-wrong-checksum",
    "accepts-wrong-counter", "no-bus-off-recovery", "never-sleeps", "no-debounce", "loses-dtcs",
    "no-reaction",
    "ignores-conditions", "no-ageing", "no-displacement", "no-session-timeout",
    "write-without-security", "keeps-security", "answers-functional", "high-current",
    "resets", "stuck-output", "wrong-identifier-length", "no-lock-time", "ignores-invalid",
    "weak-at-low-voltage", "hangs-after-slow-drop", "floods-bus", "sends-unknown", "high-load",
    "clips-signals", "mixes-up-states", "no-fault-state",
    "stuck-input", "dead-output", "wrong-adc", "wrong-pwm-frequency", "wrong-pwm-input",
    "peripheral-errors", "error-frames", "overload",
]  # fmt: skip
"""What can be broken on purpose, to see whether the tests find it"""

type Values = dict[str, Any]
