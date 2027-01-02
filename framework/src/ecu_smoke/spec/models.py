"""The files that people write: test cases, blocks, projects and benches."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from ecu_smoke.spec.types import CanId, DataId, Did, Dtc, Duration

# `- power.on` is the same as `- power.on: {}`
RawStep = Annotated[
    dict[str, Any], BeforeValidator(lambda v: {v: None} if isinstance(v, str) else v)
]
Steps = list[RawStep]
TestId = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)*-\d{3}$")]
Choice = Annotated[
    str, Field(pattern=r"^[A-Z*][A-Z0-9*-]*(\[.+\])?$", examples=["COM-*", "FM-002[LampOpen]"])
]
"""One test, one row of it, or several with a star"""
Reason = Annotated[str, Field(min_length=5)]
Name = Annotated[str, Field(pattern=r"^[A-Za-z_]\w*$")]
Version = Annotated[str, Field(examples=[">=1.2,<2"])]
Url = Annotated[str, Field(pattern=r"^https?://[^\s]+$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- Tests

type Method = Literal["requirements", "interface", "fault-injection", "resource-usage"]
"""What kind of test it is, in the words of ISO 26262-6"""
type Design = Literal[
    "requirements-analysis", "equivalence-classes", "boundary-values", "error-guessing",
    "functional-dependencies", "operational-use-cases",
]  # fmt: skip
"""How somebody has found the values and the steps of the test"""


class TestCase(Model):
    __test__ = False  # not a test of pytest

    id: TestId
    title: str
    component: str = Field("", description="Filled in from the ID when it is empty")
    level: Literal["smoke", "full"] = "full"
    objective: str = Field("", description="Why this test exists, for the test specification")
    precondition: str = "The ECU is powered and communicates."
    references: list[str] = Field([], description="Requirements or rules that it checks")
    methods: list[Method] = Field([], description="What kind of test it is")
    design: list[Design] = Field([], description="How its values and steps were found")
    status: Literal["draft", "approved"] = Field(
        "draft", description="approved: a second person has reviewed this test in Git"
    )
    owner: str = Field("", description="Person or team that keeps this test up to date")
    tags: list[Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]*$")]] = Field(
        [], description="To choose tests: `tag:lamp`"
    )
    data: dict[str, str] = Field(
        {}, description="Project data that it needs: name and what to fill in"
    )
    for_each: str | None = Field(None, description="List of the project. One result for each row")
    smoke_if: str | None = Field(
        None, description="Field of a row that also puts this row into the smoke run"
    )
    before_each: bool = Field(True, description="Run the steps `before_each` of the test set first")
    timeout: Duration = Field("2min", validate_default=True)
    replaces: TestId | None = Field(
        None, description="Test of a layer below that this one replaces. It does not run then"
    )
    setup: Steps = []
    steps: Annotated[Steps, Field(min_length=1)]
    teardown: Steps = []

    @model_validator(mode="after")
    def _component(self) -> TestCase:
        self.component = self.component or self.id.split("-")[0]
        return self


class Block(Model):
    """Steps that several tests use, with `use: name`."""

    description: str = ""
    inputs: dict[str, Any] = Field({}, description="Inputs with their default. null: required")
    replaces: Reason | None = Field(
        None, description="Why it replaces the block of a layer below. That one stays as name@layer"
    )
    steps: Annotated[Steps, Field(min_length=1)]


type ParameterType = Literal[
    "any", "number", "count", "time", "text", "flag", "bytes", "did", "dtc", "dtcs", "message",
    "signal", "variable", "rail", "line", "steps", "group", "rows",
]  # fmt: skip


class Parameter(Model):
    """A value that tests use and a project gives. With its type, a mistake is found before the
    run, and people see what to fill in."""

    type: ParameterType = "any"
    about: str = Field("", description="What to fill in")
    unit: str = ""
    default: Any = Field(None, description="Counts until a layer or the project says otherwise")
    min: float | None = Field(None, description="For numbers. Of a time: in seconds")
    max: float | None = None
    choices: list[Any] = []
    needed: bool = Field(False, description="Of a row: it is wrong without this field")
    fields: dict[Name, Parameter] = Field({}, description="Of a group or of rows")

    @model_validator(mode="after")
    def _fits(self) -> Parameter:
        if self.fields and self.type not in ("group", "rows"):
            raise ValueError("only a group and rows have fields")
        return self


class Rows(Model):
    """A list of the project. A test with `for_each` runs once for each of its rows."""

    about: str = ""
    fields: dict[Name, Parameter] = {}


class TestFile(Model):
    __test__ = False

    parameters: dict[Name, Parameter] = Field({}, description="Values that the tests use")
    lists: dict[Name, Rows] = Field({}, description="Lists that the tests use")
    blocks: dict[str, Block] = {}
    tests: list[TestCase] = []


class SetInfo(Model):
    """set.yaml, at the top of the folder of a layer. See docs/layers.md."""

    name: str
    version: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    team: str = Field("", description="Who looks first when one of its tests fails")
    needs: dict[str, Version] = Field(
        {}, description="`framework` or the folder of another layer, and its version: >=1.2,<2"
    )
    components: dict[str, str] = Field({}, description="Short name and full name")
    gate: str | None = Field(None, description="Component whose failure stops the rest of the run")
    before_each: Steps = Field([], description="Without it: as in the layer below")


@dataclass
class Layer:
    """A folder with tests, blocks and defaults that several projects share"""

    key: str  # name of the folder
    folder: Path
    info: SetInfo
    defaults: dict[str, Any] = field(default_factory=dict)


def giver(origin: Mapping[str, str], place: str) -> str:
    """Who has given a value, or everything around it. Empty: nobody"""
    while place and place not in origin:
        place = place.rpartition(".")[0]
    return origin.get(place, "")


# ---- Pipeline


class Stage(Model):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    when: Literal["success", "failure", "always"] = Field(
        "success", description="Runs if everything before was successful, if not, or always"
    )
    retries: int = Field(0, ge=0, le=5, description="More tries after a failure or an error")
    timeout: Duration = Field("2h", validate_default=True)
    steps: Annotated[Steps, Field(min_length=1)]


class Pipeline(Model):
    title: str = ""
    description: str = ""
    variables: dict[str, str | int | float | bool] = Field(
        {}, description="For ${var.name}. The start of a run can change them"
    )
    stages: Annotated[list[Stage], Field(min_length=1)]

    @model_validator(mode="after")
    def _names(self) -> Pipeline:
        names = [stage.name for stage in self.stages]
        if len(set(names)) < len(names):
            raise ValueError("every stage needs an own name")
        for stage in self.stages:
            if stage.retries and any("suite.run" in step for step in stage.steps):
                raise ValueError(f"{stage.name}: a stage with tests cannot have retries")
        return self


# ---- Project


type Numbers = int | list[int]


class OwnProfile(Model):
    """A protection that is not from AUTOSAR, see docs/e2e.md. Without `formula` and `python` it is
    only a counter."""

    about: str = ""
    formula: str | None = Field(None, description="crc8(0x1D, 0xFF, 0xFF, DataID, data)")
    python: str | None = Field(None, description="file.py:function, called with (data, values)")
    counter_min: int = Field(0, ge=0)
    counter_max: int | None = Field(None, description="Empty: the highest value of the signal")

    @model_validator(mode="after")
    def _one(self) -> OwnProfile:
        if self.formula and self.python:
            raise ValueError("needs either formula or python")
        return self


class Protection(Model):
    """Counter, checksum and data ID in a message, see docs/e2e.md."""

    profile: str = Field("e2e-p01", description="Of AUTOSAR, or a name from `e2e_profiles`")
    data_id: DataId | None = None
    data_ids: list[DataId] | None = Field(None, description="Profiles 2 and 22: 16 numbers")
    data_id_mode: Literal["both", "alternating", "low", "nibble"] = Field(
        "both", description="Profiles 1 and 11: which part of the data ID is in the checksum"
    )
    counter: str | None = Field(None, description="Signal. Empty: the place of the profile")
    checksum: str | None = Field(None, description="Signal. Empty: the place of the profile")
    first_byte: int = Field(0, ge=0, description="First protected byte")
    last_byte: int | None = Field(None, ge=0, description="Empty: the last one of the message")
    offset: int = Field(0, ge=0, description="AUTOSAR: bits from there to the header")
    source_id: Annotated[DataId, Field(le=0xFFFFFFF)] | None = Field(
        None, description="Profiles with an m"
    )
    message_type: Literal["request", "response"] | None = None
    message_result: Literal["ok", "error"] | None = None
    values: dict[str, Numbers] = Field({}, description="What the own profile needs to know")


class ProjectBus(Model):
    database: str = Field(description="DBC, ARXML, KCD or SYM file")
    node: str = Field(description="Name of the ECU under test in this file")
    protection: dict[str, Protection] = {}
    initial: dict[str, dict[str, Any]] = Field({}, description="Start values: message, signal")
    network_management: list[str] = Field([], description="Messages that keep the bus awake")


class Security(Model):
    """How a key is calculated from a seed. Exactly one of the two."""

    python: str | None = Field(None, description="file.py:function, called with (seed, level)")
    dll: str | None = Field(None, description="DLL with GenerateKeyEx or GenerateKeyExOpt")

    @model_validator(mode="after")
    def _one(self) -> Security:
        if bool(self.python) == bool(self.dll):
            raise ValueError("needs either python or dll")
        return self


class UdsConfig(Model):
    bus: str
    request_id: CanId
    response_id: CanId
    functional_id: CanId | None = None
    extended_ids: bool = False
    padding: int | None = 0xCC
    p2: Duration = Field("50ms", validate_default=True)
    p2_star: Duration = Field("5s", validate_default=True)
    transport_margin: Duration = Field(
        "100ms", validate_default=True, description="Added to P2 for the PC and the CAN interface"
    )
    keep_alive: Duration = Field("2s", validate_default=True)
    security: Security | None = None


class ListSource(Model):
    """Takes the rows of a list from the database of a bus."""

    from_bus: str
    direction: Literal["sent", "received"]
    protected: bool = Field(False, description="Only messages with counter and checksum")
    leave_out: list[str] = []


class CommandConfig(Model):
    run: Annotated[list[str], Field(min_length=1)]
    folder: str | None = None
    exit_codes: list[int] = [0]
    timeout: Duration = Field("5min", validate_default=True)


class FlashProfile(Model):
    route: Literal["trace32", "command", "ssh"]
    script: str | None = Field(None, description="trace32: PRACTICE script")
    arguments: list[str] = []
    command: str | None = Field(None, description="command: its name. ssh: what to run there")
    host: str | None = Field(None, description="ssh: name of the device in the bench file")
    upload: dict[str, str] = Field({}, description="ssh: local file and its place on the host")
    timeout: Duration = Field("10min", validate_default=True)

    @model_validator(mode="after")
    def _complete(self) -> FlashProfile:
        needed = {"trace32": ["script"], "command": ["command"], "ssh": ["host", "command"]}
        missing = [name for name in needed[self.route] if not getattr(self, name)]
        if missing:
            raise ValueError(f"route {self.route} needs {', '.join(missing)}")
        return self


class Writable(Model):
    """What tests may change in the ECU. Everything else is refused before the run."""

    variables: list[str] = Field([], description="Names, also with *: Test_*")
    identifiers: list[Did] = []
    routines: list[Did] = []


class Adjustment(Model):
    """Changes a test of a layer below without a copy, so that it still gets all improvements."""

    reason: Reason
    level: Literal["smoke", "full"] | None = None
    timeout: Duration | None = None
    owner: str | None = None
    values: dict[str, Any] = Field({}, description="Other values, only for these tests")
    setup: Steps = Field([], description="More steps before those of the test")
    teardown: Steps = Field([], description="More steps after those of the test")


class RequirementSource(Model):
    """An export of the requirements as CSV. The tool that it comes from stays the master."""

    file: str = Field(description="CSV file, separated by comma, semicolon or tab")
    ids: str = Field(
        description="How its IDs look. A reference that fits and is not in the file is a mistake",
        examples=["SWR-*"],
    )
    columns: dict[Literal["id", "title", "asil"], str] = Field(
        {}, description="Names of the columns. Empty: ID, Title and ASIL"
    )
    only: dict[str, list[str]] = Field(
        {}, description="Column and the values that count: `Verified by: [Smoke test]`"
    )


class Deviation(Model):
    """An open point that somebody has accepted. The verdict of the test does not change."""

    reason: Reason
    approved_by: Annotated[str, Field(min_length=2)]
    until: date | None = Field(None, description="Last day on which it counts")


class Release(Model):
    """What a run has to show before a person releases the build, see docs/release.md."""

    level: Literal["smoke", "full"] = Field("full", description="Tests that all need a result")
    requirements: bool = Field(False, description="Every requirement of the files has passed")
    approved: bool = Field(False, description="Every test that counts is approved")
    calibrated: bool = Field(False, description="All equipment of the bench is calibrated")
    simulation: bool = Field(False, description="A run on the simulated ECU counts too")
    deviations: dict[str, Deviation] = Field(
        {}, description="Test, row of a test, or requirement, and why it may stay open"
    )


class Project(Model):
    """project.yaml. A layer can have the same content, without the names, in its defaults.yaml."""

    project: str
    title: str = ""
    layers: list[str] = Field(
        [], description="Folders of layers above the platform tests, such as ../../customers/oem-a"
    )
    needs: dict[str, Version] = Field(
        {}, description="`framework` or the folder of a layer, and its version: >=1.2,<2"
    )
    platform_tests: str | None = Field(
        None, description="Version of the platform tests, such as 1.0.0 or >=1.0,<2"
    )
    components: list[str] | None = Field(None, description="Only these. Empty: all")
    build: dict[str, Any] = Field({}, description="Data of the build, such as sw_version and elf")
    buses: dict[str, ProjectBus] = {}
    e2e_profiles: dict[str, OwnProfile] = Field(
        {}, description="Checksums and counters that are not from AUTOSAR"
    )
    uds: UdsConfig | None = None
    values: dict[str, Any] = {}
    lists: dict[str, list[dict[str, Any]] | ListSource] = {}
    writable: Writable = Field(default_factory=lambda: Writable.model_validate({}))
    commands: dict[str, CommandConfig] = {}
    flash: dict[str, FlashProfile] = {}
    skip: dict[Choice, Reason] = Field({}, description="Test and why it is switched off")
    adjust: dict[Choice, Adjustment] = Field({}, description="Test and what is different here")
    references: dict[Choice, list[str]] = Field(
        {}, description="Test of a layer, and the IDs in codebeamer, DOORS or your documents"
    )
    reference_links: dict[str, Url] = Field(
        {}, description="Where a reference is: `CB-*: https://alm.example.com/cb/issue/*`"
    )
    requirements: dict[str, RequirementSource] = Field(
        {}, description="Exports from codebeamer, DOORS or Excel, to see what has no test"
    )
    release: Release | None = Field(None, description="When a build can be released")
    folder: Path = Field(Path("."), exclude=True)
    stack: list[Layer] = Field([], exclude=True, repr=False)
    own: dict[str, Any] = Field({}, exclude=True, repr=False)  # without the layers
    origin: dict[str, str] = Field({}, exclude=True, repr=False)

    def path(self, name: str) -> Path:
        """A file of the project, or else of the uppermost layer that has it"""
        folders = [self.folder, *(layer.folder for layer in reversed(self.stack))]
        return next((f / name for f in folders if (f / name).exists()), self.folder / name)

    def reviewed(self, name: str) -> Path | None:
        """The same for a file that somebody can name on the web page. It must be in the folder of
        the project or of one of its layers, and `..` does not lead out of there."""
        for folder in [self.folder, *(layer.folder for layer in reversed(self.stack))]:
            path = (folder / name).resolve()
            if path.is_relative_to(folder.resolve()) and path.is_file():
                return path
        return None

    def origin_of(self, place: str) -> str:
        """The layer that has given a value, such as `values.tolerance`"""
        return giver(self.origin, place) or "project"

    @model_validator(mode="after")
    def _faults(self) -> Project:
        rows = self.lists.get("faults")
        if isinstance(rows, list):
            seen: dict[int, int] = {}
            for number, row in enumerate(rows, 1):
                if row.get("dtc") is None:
                    raise ValueError(f"lists.faults, {row.get('name', number)}: dtc is missing")
                dtc = _Fault.model_validate({"dtc": row.get("dtc")}).dtc
                if dtc in seen:
                    raise ValueError(f"faults: rows {seen[dtc]} and {number} have DTC 0x{dtc:06X}")
                seen[dtc] = number
        return self


class _Fault(Model):
    dtc: Dtc


# ---- Bench


class BenchBus(Model):
    interface: str = Field(description="Of python-can: vector, virtual and others")
    channel: int | str
    bitrate: int = 500_000
    fd: bool = False
    data_bitrate: int | None = None
    options: dict[str, Any] = Field({}, description="More options of the interface: app_name")

    @property
    def switches_rate(self) -> bool:
        """Whether frames of CAN FD send their data with the faster bit rate"""
        return self.fd and self.data_bitrate is not None

    @model_validator(mode="after")
    def _fast(self) -> BenchBus:
        if self.data_bitrate is not None and not self.fd:
            raise ValueError("data_bitrate needs fd: true")
        return self


class Rail(Model):
    device: str
    channel: int
    voltage: float
    current: float = Field(description="Current limit in A")
    max_voltage: float
    min_voltage: float = 0.0
    trip_current: float | None = Field(
        None, gt=0, description="A. If it takes more for `trip_time`, the bench switches it off"
    )
    trip_time: Duration = Field("500ms", validate_default=True)

    @model_validator(mode="after")
    def _limits(self) -> Rail:
        if self.trip_current is not None and self.trip_current >= self.current:
            raise ValueError(
                "trip_current must be lower than current, the limit of the supply. Else the "
                "supply limits the current first, and nobody sees it"
            )
        if not self.min_voltage <= self.voltage <= self.max_voltage:
            raise ValueError("voltage must be between min_voltage and max_voltage")
        return self


class NeverTogether(Model):
    lines: Annotated[list[str], Field(min_length=2)]
    reason: Reason


class Safety(Model):
    """What the bench does by itself while nobody looks. With it, each run has supply.csv."""

    period: Duration = Field(
        "500ms", validate_default=True, description="How often voltage and current are read"
    )
    never_together: list[NeverTogether] = Field(
        [], description="Lines of which only one can be active at a time"
    )
    max_active: dict[str, Duration] = Field(
        {}, description="Line and the longest time. Then the bench releases it"
    )


class Equipment(Model):
    """A measuring device of the bench, for the report and for an audit"""

    about: str = Field("", description="Product and what it measures")
    serial: str = ""
    certificate: str = Field("", description="Number of the calibration certificate")
    calibrated_until: date | None = Field(
        None, description="Last valid day. Empty: it needs no calibration"
    )


class BenchConfig(Model):
    bench: str
    title: str = ""
    simulation: str | None = Field(None, description="File of the simulated ECU. Empty: a real one")
    buses: dict[str, BenchBus] = {}
    devices: dict[str, dict[str, Any]] = {}
    rails: dict[str, Rail] = {}
    equipment: dict[str, Equipment] = Field({}, description="Measuring devices, with calibration")
    safety: Safety | None = None
    self_test: Steps = Field(
        [], description="Steps that show that the bench itself works: `ecu-smoke check --self-test`"
    )
    folder: Path = Field(Path("."), exclude=True)

    @model_validator(mode="after")
    def _rails(self) -> BenchConfig:
        for name, rail in self.rails.items():
            if rail.device not in self.devices:
                raise ValueError(f"rail {name}: there is no device {rail.device}")
        return self

    @model_validator(mode="after")
    def _lines(self) -> BenchConfig:
        """A line that is there twice would switch the wrong relay, and nobody would notice."""
        found: dict[str, str] = {}
        for device, settings in self.devices.items():
            lines = settings.get("lines")
            for line in lines if isinstance(lines, dict) else {}:
                if line in found:
                    raise ValueError(f"line {line} is there twice: {found[line]} and {device}")
                found[line] = device
        if self.safety:
            named = {x for rule in self.safety.never_together for x in rule.lines}
            if unknown := sorted((named | set(self.safety.max_active)) - set(found)):
                raise ValueError(f"safety: there is no line {', '.join(unknown)}")
        return self

    @property
    def supervised(self) -> Safety | None:
        """A limit for the current needs somebody who looks at it."""
        if self.safety is None and any(r.trip_current for r in self.rails.values()):
            return Safety.model_validate({})
        return self.safety
