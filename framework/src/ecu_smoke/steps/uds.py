from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from ecu_smoke.engine.context import Context
from ecu_smoke.errors import CheckFailed, NotSetUp, SpecError
from ecu_smoke.spec.types import Byte, Did, Dtc, Duration, HexBytes, format_duration
from ecu_smoke.steps.base import Step, hexa, step, timing
from ecu_smoke.uds import dtc as faults
from ecu_smoke.uds.client import Response, code_name, positive
from ecu_smoke.uds.security import calculate_key

SESSIONS = {"default": 1, "programming": 2, "extended": 3}
type Bit = Literal[
    "test_failed", "failed_this_cycle", "pending", "confirmed", "not_completed_since_clear",
    "failed_since_clear", "not_completed_this_cycle", "warning",
]  # fmt: skip


def _session(value: Any) -> Any:
    return SESSIONS.get(value, value) if isinstance(value, str) else value


def may_write(project, kind: str, number: int) -> None:
    if number not in getattr(project.writable, kind):
        raise SpecError(f"0x{number:04X} is not in `writable: {kind}` of the project")


class _Uds(Step):
    def needs(self, project):
        if not project.uds:
            raise NotSetUp("the project has no `uds`")
        return {f"bus:{project.uds.bus}"}


class _Request(_Uds):
    code: Byte | None = Field(None, description="Expected negative response code")

    def ask(self, ctx: Context, request: bytes) -> bytes | None:
        """The positive answer, or None if the expected refusal came."""
        response = ctx.bench.uds.request(request)
        ctx.log(f"{request.hex(' ').upper()} -> {response or 'no answer'}")
        if response:
            name = f"{request[: 3 if request[0] in (0x22, 0x2E, 0x2F) else 2].hex(' ').upper()}"
            ctx.measure(f"Response time of {name}", response.first * 1000, "ms")
        if self.code is None:
            return positive(response, request)
        expect_code(response, request, self.code)
        return None

    def refused(self) -> str:
        return f"refused with {code_name(self.code or 0)}"


def expect_code(response: Response | None, request: bytes, code: int) -> None:
    if response is None or response.code != code:
        raise CheckFailed(
            f"{request.hex(' ').upper()}: expected {code_name(code)}, "
            f"but got {response or 'no answer'}"
        )


def _outcome(a: dict, good: str) -> str:
    code = a.get("code")
    return good if code is None else f"Refused with {hexa(code, 2)}"


@step("uds.session")
class UdsSession(_Request):
    """Changes the diagnostic session"""

    type: Annotated[int, BeforeValidator(_session), Field(ge=1, le=0x7E)] = Field(
        description="default, extended, programming, or a number",
        json_schema_extra={"examples": list(SESSIONS)},
    )
    keep_alive: bool = Field(True, description="Sends TesterPresent, so that the session stays")
    short = "type"

    def run(self, ctx: Context):
        self.ask(ctx, bytes([0x10, self.type]))
        if self.code is None:
            ctx.bench.uds.keep_alive(self.keep_alive and self.type != 1)

    @classmethod
    def text(cls, a):
        alive = " without TesterPresent" if a.get("keep_alive") is False else ""
        return f"Request the session `{a['type']}`{alive}", _outcome(a, "Positive answer")


@step("uds.unlock")
class UdsUnlock(_Request):
    """Security access: requests a seed and sends the key"""

    level: Annotated[int, Field(ge=1, le=0x7D)] = Field(description="Sub-function for the seed: 1")
    key: Literal["correct", "wrong"] = "correct"
    short = "level"

    @model_validator(mode="after")
    def _odd(self):
        if self.level % 2 == 0:
            raise ValueError("level is the odd number that requests the seed")
        return self

    def check(self, project, databases):
        if not project.uds.security:
            raise NotSetUp("uds.security is missing in the project data")

    def run(self, ctx: Context):
        request = bytes([0x27, self.level])
        seed = positive(ctx.bench.uds.request(request), request)[1:]
        if not any(seed) and self.key == "correct":
            return "already unlocked"
        config = ctx.project.uds.security if ctx.project.uds else None
        key = calculate_key(config, ctx.project.folder, seed, self.level)
        if self.key == "wrong":
            key = bytes([key[0] ^ 0xFF]) + key[1:]
        self.ask(ctx, bytes([0x27, self.level + 1]) + key)

    @classmethod
    def text(cls, a):
        key = a.get("key", "correct")
        return f"Send the {key} key for level {a['level']}", _outcome(a, "Unlocked")


@step("uds.read")
class UdsRead(_Request):
    """Reads an identifier (0x22)"""

    did: Did
    equals: HexBytes | None = None
    text_equals: str | None = Field(None, description="Compares the content as text")
    length: int | None = Field(None, description="Number of bytes")
    save: str | None = Field(None, description="Name for ${saved.name} in later steps")
    short = "did"

    def run(self, ctx: Context):
        answer = self.ask(ctx, b"\x22" + self.did.to_bytes(2))
        if answer is None:
            return self.refused()
        if answer[:2] != self.did.to_bytes(2):
            raise CheckFailed(f"0x{self.did:04X}: the answer is for {answer[:2].hex()}")
        data = answer[2:]
        shown = data.hex(" ").upper()
        if self.length is not None and len(data) != self.length:
            raise CheckFailed(f"0x{self.did:04X} has {len(data)} bytes, expected {self.length}")
        if self.equals is not None and data != self.equals:
            raise CheckFailed(f"0x{self.did:04X} is {shown}")
        if self.text_equals is not None:
            found = data.rstrip(b"\x00\xff ").decode("ascii", "replace")
            if found != self.text_equals:
                raise CheckFailed(f"0x{self.did:04X} is {found!r}, expected {self.text_equals!r}")
            shown = found
        if self.save:
            ctx.saved[self.save] = data.hex(" ").upper()
        return shown

    @classmethod
    def text(cls, a):
        expected = []
        if a.get("length") is not None:
            expected.append(f"{a['length']} bytes")
        if a.get("equals") is not None or a.get("text_equals") is not None:
            expected.append(f"content {a.get('equals') or a.get('text_equals')}")
        good = ", ".join(expected) or "Positive answer"
        return f"Read identifier {hexa(a['did'], 4)}", _outcome(a, good)


@step("uds.write")
class UdsWrite(_Request):
    """Writes an identifier (0x2E)"""

    did: Did
    data: HexBytes

    def check(self, project, databases):
        may_write(project, "identifiers", self.did)

    def run(self, ctx: Context):
        self.ask(ctx, b"\x2e" + self.did.to_bytes(2) + self.data)

    @classmethod
    def text(cls, a):
        what = f"Write {a['data']} to identifier {hexa(a['did'], 4)}"
        return what, _outcome(a, "Positive answer")


@step("uds.routine")
class UdsRoutine(_Request):
    """Starts or stops a routine, or asks for its result (0x31)"""

    routine: Did
    action: Literal["start", "stop", "result"] = "start"
    data: HexBytes = b""
    result: HexBytes | None = Field(None, description="How the result must start")

    def check(self, project, databases):
        may_write(project, "routines", self.routine)

    def run(self, ctx: Context):
        kind = {"start": 1, "stop": 2, "result": 3}[self.action]
        answer = self.ask(ctx, bytes([0x31, kind]) + self.routine.to_bytes(2) + self.data)
        if answer is None:
            return self.refused()
        found = answer[3:]
        if self.result is not None and not found.startswith(self.result):
            raise CheckFailed(f"routine 0x{self.routine:04X} returned {found.hex(' ').upper()}")
        return found.hex(" ").upper()

    @classmethod
    def text(cls, a):
        words = {"start": "Start", "stop": "Stop", "result": "Request the result of"}
        what = f"{words[a.get('action', 'start')]} routine {hexa(a['routine'], 4)}"
        good = f"Result {a['result']}" if a.get("result") else "Positive answer"
        return what, _outcome(a, good)


@step("uds.io")
class UdsIo(_Request):
    """Takes over an output, or gives it back to the ECU (0x2F)"""

    did: Did
    action: Literal["adjust", "release"]
    data: HexBytes = b""

    def check(self, project, databases):
        may_write(project, "identifiers", self.did)

    def run(self, ctx: Context):
        kind = 3 if self.action == "adjust" else 0
        self.ask(ctx, b"\x2f" + self.did.to_bytes(2) + bytes([kind]) + self.data)

    @classmethod
    def text(cls, a):
        did = hexa(a["did"], 4)
        if a["action"] == "adjust":
            return f"Set output {did} to {a.get('data')}", _outcome(a, "Positive answer")
        return f"Give output {did} back to the ECU", _outcome(a, "Positive answer")


@step("uds.reset")
class UdsReset(_Request):
    """Resets the ECU (0x11)"""

    type: Literal["hard", "key_off_on", "soft"] = "hard"
    short = "type"

    def run(self, ctx: Context):
        kind = {"hard": 1, "key_off_on": 2, "soft": 3}[self.type]
        self.ask(ctx, bytes([0x11, kind]))
        if self.code is None:
            ctx.bench.uds.keep_alive(False)

    @classmethod
    def text(cls, a):
        return f"Request a {a.get('type', 'hard')} reset", _outcome(a, "Positive answer")


@step("uds.raw")
class UdsRaw(_Uds):
    """Sends any request"""

    request: HexBytes
    starts_with: HexBytes | None = Field(None, description="How the answer must start")
    code: Byte | None = Field(None, description="Expected negative response code")
    silent: bool = Field(False, description="No answer is expected")
    functional: bool = Field(False, description="To all ECUs, with the functional address")
    max_time: Duration | None = Field(None, description="Limit for the first answer")
    save: str | None = None
    short = "request"

    @model_validator(mode="after")
    def _one(self):
        if sum([self.starts_with is not None, self.code is not None, self.silent]) > 1:
            raise ValueError("needs only one of starts_with, code and silent")
        return self

    def check(self, project, databases):
        if self.functional and project.uds.functional_id is None:
            raise NotSetUp("uds.functional_id is missing in the project data")
        # A write in disguise follows the same rule. A refused one changes nothing.
        if self.request[:1] in (b"\x2e", b"\x2f") and len(self.request) >= 3:
            may_write(project, "identifiers", int.from_bytes(self.request[1:3]))

    def run(self, ctx: Context):
        request = self.request
        response = ctx.bench.uds.request(request, self.functional)
        shown = request.hex(" ").upper()
        ctx.log(f"{shown} -> {response or 'no answer'}")
        if self.silent:
            if response is not None:
                raise CheckFailed(f"{shown}: expected no answer, but got {response}")
            return "no answer"
        if self.code is not None:
            expect_code(response, request, self.code)
        else:
            positive(response, request)
        assert response is not None  # both lines above see to it
        if self.code is None:
            if self.starts_with is not None and not response.data.startswith(self.starts_with):
                raise CheckFailed(f"{shown} was answered with {response}")
        if self.save:
            ctx.saved[self.save] = response.data.hex(" ").upper()
        took = format_duration(round(response.first, 4))
        limit = self.max_time * 1000 if self.max_time is not None else None
        ctx.measure(f"Response time of {shown[:8]}", response.first * 1000, "ms", high=limit)
        if self.max_time is not None and response.first > self.max_time:
            raise CheckFailed(f"{shown}: the first answer took {took}")
        extra = f", {response.pending} times pending" if response.pending else ""
        return f"{response} after {took}{extra}"

    @classmethod
    def text(cls, a):
        what = f"Send {a['request']}" + (" to all ECUs" if a.get("functional") else "")
        if a.get("silent"):
            return what, "No answer"
        good = f"Answer {a['starts_with']}" if a.get("starts_with") else "Positive answer"
        limit = f" within {a['max_time']}" if a.get("max_time") else ""
        return what, _outcome(a, good) + limit


# ---- Fault memory


@step("uds.clear_dtc")
class UdsClearDtc(_Request):
    """Clears the fault memory, or one DTC (0x14)"""

    dtc: Dtc = Field(0xFFFFFF, description="Empty: all")
    short = "dtc"

    def run(self, ctx: Context):
        self.ask(ctx, b"\x14" + self.dtc.to_bytes(3))

    @classmethod
    def text(cls, a):
        what = "the fault memory" if a.get("dtc") is None else f"DTC {hexa(a['dtc'], 6)}"
        return f"Clear {what}", _outcome(a, "Positive answer")


@step("uds.dtc")
class UdsDtc(_Uds):
    """Checks bits in the status of a DTC (0x19 02)"""

    dtc: Dtc
    set: list[Bit] = []
    not_set: list[Bit] = []
    within: Duration = 0.0
    holds: Duration = 0.0

    @model_validator(mode="after")
    def _something(self):
        if not self.set and not self.not_set:
            raise ValueError("needs set or not_set")
        return self

    def run(self, ctx: Context):
        on = sum(faults.BITS[bit] for bit in self.set)
        off = sum(faults.BITS[bit] for bit in self.not_set)

        def read() -> int:
            # A DTC without any bit is not in the answer.
            return faults.read_all(ctx.bench.uds).get(self.dtc, 0)

        return ctx.expect(
            f"DTC 0x{self.dtc:06X}",
            read,
            lambda status: status & on == on and not status & off,
            self.within,
            self.holds,
            faults.status_text,
        )

    @classmethod
    def text(cls, a):
        def words(key):
            bits = a.get(key)
            return ", ".join(bits) if isinstance(bits, list) else bits

        parts = [f"{words('set')} set"] if a.get("set") else []
        parts += [f"{words('not_set')} not set"] if a.get("not_set") else []
        what = f"Read the status of DTC {hexa(a['dtc'], 6)}"
        return what, "; ".join(parts).replace("_", " ") + timing(a)


@step("uds.no_dtc")
class UdsNoDtc(_Uds):
    """Checks that no DTC has these bits, except the allowed ones"""

    bits: list[Bit] = ["test_failed", "confirmed"]
    allowed: list[Dtc] = []

    def run(self, ctx: Context):
        mask = sum(faults.BITS[bit] for bit in self.bits)
        found = {
            code: status
            for code, status in faults.read_all(ctx.bench.uds, mask).items()
            if status & mask and code not in self.allowed
        }
        if found:
            rows = "; ".join(f"0x{c:06X} {faults.status_text(s)}" for c, s in found.items())
            raise CheckFailed(f"unexpected DTC: {rows}")
        return "none"

    @classmethod
    def text(cls, a):
        return "Read all DTCs", f"None is active, except {a.get('allowed') or 'nothing'}"


class FrameValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    did: Did
    length: int
    equals: HexBytes | None = None
    min: float | None = None
    max: float | None = None


@step("uds.freeze_frame")
class UdsFreezeFrame(_Uds):
    """Checks what the ECU has stored together with a DTC (0x19 04)"""

    dtc: Dtc
    values: list[FrameValue] = Field(min_length=1, description="All identifiers of the frame")

    def run(self, ctx: Context):
        frame = faults.freeze_frame(ctx.bench.uds, self.dtc)
        if frame is None:
            raise CheckFailed(f"DTC 0x{self.dtc:06X} has no freeze frame")
        found = faults.split_identifiers(frame.data, {v.did: v.length for v in self.values})
        shown = ", ".join(f"0x{d:04X} = {b.hex(' ').upper()}" for d, b in found.items())
        for value in self.values:
            if value.did not in found:
                raise CheckFailed(f"0x{value.did:04X} is not in the freeze frame: {shown}")
            number = int.from_bytes(found[value.did])
            wrong = (
                (value.equals is not None and found[value.did] != value.equals)
                or (value.min is not None and number < value.min)
                or (value.max is not None and number > value.max)
            )
            if wrong:
                raise CheckFailed(f"0x{value.did:04X} is wrong: {shown}")
        return shown

    @classmethod
    def text(cls, a):
        return f"Read the freeze frame of DTC {hexa(a['dtc'], 6)}", "All identifiers are as defined"
