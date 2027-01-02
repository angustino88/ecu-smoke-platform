import time
from typing import Literal

from pydantic import Field, model_validator

from ecu_smoke.can.protection import Error
from ecu_smoke.engine.context import Context
from ecu_smoke.errors import BenchError, CheckFailed, NotSetUp, SpecError
from ecu_smoke.spec.types import CanId, Duration, HexBytes, format_duration
from ecu_smoke.steps.base import Step, hexa, limits, step, timing


class _Bus(Step):
    bus: str | None = Field(None, description="Name of the bus. Empty: the first one")

    def bus_name(self, project) -> str:
        name = self.bus or next(iter(project.buses), None)
        if not name:
            raise NotSetUp("the project has no `buses`")
        return name

    def needs(self, project):
        return {f"bus:{self.bus_name(project)}"}

    def channel(self, ctx: Context):
        return ctx.bench.can(self.bus_name(ctx.project))


class _Message(_Bus):
    message: str

    def check(self, project, databases):
        name = self.bus_name(project)
        if name not in databases:
            raise SpecError(f"the project has no bus {name}")
        databases[name].message(self.message)
        if signal := getattr(self, "signal", None):
            databases[name].signal(self.message, signal)


class _Receives(_Message):
    """For messages that the ECU sends"""

    def check(self, project, databases):
        super().check(project, databases)
        database = databases[self.bus_name(project)]
        if self.message not in {m.name for m in database.sent}:
            raise SpecError(f"{self.message} is not sent by {database.config.node}")


@step("can.restbus")
class CanRestbus(_Bus):
    """Starts or stops the messages of all other ECUs"""

    action: Literal["start", "stop"]
    short = "action"

    def run(self, ctx: Context):
        restbus = self.channel(ctx).restbus
        restbus.start() if self.action == "start" else restbus.stop()

    @classmethod
    def text(cls, a):
        return f"{a['action'].capitalize()} the messages of the other ECUs", ""


@step("can.signal")
class CanSignal(_Message):
    """Changes a signal that the ECU receives. The end of the test sets the start value again."""

    signal: str
    value: float
    raw: bool = Field(False, description="The value is the raw one, as for `invalid`")

    def run(self, ctx: Context):
        restbus = self.channel(ctx).restbus
        first = restbus.initial(self.message, self.signal)
        ctx.undo(
            f"set {self.signal} back",
            lambda: restbus.set_signal(self.message, self.signal, first),
        )
        restbus.set_signal(self.message, self.signal, self.value, self.raw)

    @classmethod
    def text(cls, a):
        raw = " (raw value)" if a.get("raw") else ""
        return f"Send {a['message']}.{a['signal']} = {a['value']}{raw}", ""


_WRONG = {
    "counter": "with a counter that stands still",
    "counter_jump": "with a counter that jumps",
    "data_id": "with the data ID of another message",
    "length": "one byte too short",
    "length_field": "with a wrong length in its protection",
}


@step("can.message")
class CanMessage(_Message):
    """Stops a message that the ECU receives, or sends it with an error"""

    action: Literal["start", "stop", "corrupt"]
    error: Error | None = Field(
        None,
        description="`counter`: it stands still. `counter_jump`: it leaves out values. `data_id`: "
        "that of another message. `length`: one byte too short. `length_field`: wrong E2E length",
    )
    frames: int | None = Field(
        None,
        ge=1,
        le=10_000,
        description="So many wrong frames, then right ones again. The step ends after the last "
        "wrong one. Empty: wrong until the next `start`",
    )
    jump: int | None = Field(
        None, ge=2, description="How far `counter_jump` goes. Empty: half of the range"
    )

    @model_validator(mode="after")
    def _error(self):
        if (self.action == "corrupt") != (self.error is not None):
            raise ValueError("`error` belongs to the action corrupt")
        if self.frames and self.action != "corrupt":
            raise ValueError("`frames` belongs to the action corrupt")
        if self.jump and self.error != "counter_jump":
            raise ValueError("`jump` belongs to the error counter_jump")
        return self

    def check(self, project, databases):
        super().check(project, databases)
        database = databases[self.bus_name(project)]
        database.can_be_wrong(self.message, self.error)
        if self.jump and self.jump >= (span := database.protection[self.message].span):
            raise SpecError(f"the counter of {self.message} has {span} values, so jump less far")

    def run(self, ctx: Context):
        restbus = self.channel(ctx).restbus

        def normal():
            restbus.corrupt(self.message, None)
            restbus.set_active(self.message, True)

        if self.action == "start":
            return normal()
        ctx.undo(f"send {self.message} again", normal)
        if self.action == "stop":
            restbus.set_active(self.message, False)
            return None
        restbus.corrupt(self.message, self.error, self.frames, self.jump)
        if self.frames is None:
            return None
        end = time.monotonic() + 1 + 2 * self.frames * restbus.period(self.message)
        while restbus.is_corrupt(self.message):
            if time.monotonic() > end:
                raise BenchError(f"{self.message} is not sent. Is the restbus started?")
            ctx.sleep(0.002)
        return f"{self.frames} wrong frames sent"

    @classmethod
    def text(cls, a):
        message = a["message"]
        if a["action"] == "corrupt":
            what = _WRONG.get(a.get("error"), f"with a wrong {a.get('error')}")
            count = f"{a['frames']} times " if a.get("frames") else ""
            return f"Send {message} {count}{what}", ""
        words = {"start": f"Send {message} normally again", "stop": f"Stop sending {message}"}
        return words.get(a["action"], message), ""


@step("can.send")
class CanSend(_Bus):
    """Sends one frame"""

    id: CanId
    data: HexBytes
    extended: bool = False
    fd: bool | None = Field(None, description="Empty: as the bus. false: a classic frame")

    def missing(self, bench):
        bus = bench.buses.get(self.bus or "") or next(iter(bench.buses.values()), None)
        return f"{self.bus or 'the bus'} has no CAN FD" if self.fd and bus and not bus.fd else ""

    def check(self, project, databases):
        if len(self.data) > 8 and self.fd is False:
            raise SpecError("a classic frame has at most 8 bytes")

    def run(self, ctx: Context):
        self.channel(ctx).send(self.id, self.data, self.extended, self.fd)

    @classmethod
    def text(cls, a):
        return f"Send the frame {hexa(a['id'], 3)} with {a['data']}", ""


@step("can.expect")
class CanExpect(_Receives):
    """Waits for a message of the ECU, or for a value of its signal"""

    signal: str | None = None
    equals: float | None = None
    tolerance: float = 0.0
    min: float | None = None
    max: float | None = None
    within: Duration
    holds: Duration = 0.0
    since: Literal["now", "power_on"] = "now"

    @model_validator(mode="after")
    def _value(self):
        limited = any(v is not None for v in (self.equals, self.min, self.max))
        if limited != (self.signal is not None):
            raise ValueError("needs both a signal and equals, min or max, or none of them")
        return self

    def run(self, ctx: Context):
        from ecu_smoke.steps.base import NumberCheck

        channel = self.channel(ctx)
        start = ctx.powered_at if self.since == "power_on" else time.monotonic()
        if self.signal is None:
            frame = ctx.wait_for_frame(channel, self.message, start, start + self.within)
            if frame is None:
                raise CheckFailed(f"no {self.message} within {format_duration(self.within)}")
            took = (frame.seen - start) * 1000
            since = "power on" if self.since == "power_on" else "the start of the step"
            ctx.measure(f"{self.message}: time since {since}", took, "ms", high=self.within * 1000)
            return f"after {format_duration(round(frame.seen - start, 3))}"

        check = NumberCheck(
            equals=self.equals, tolerance=self.tolerance, min=self.min, max=self.max
        )
        check.within, check.holds = self.within, self.holds

        def read():
            frames = channel.frames(self.message, start)
            if not frames:
                return None
            return channel.decode(self.message, frames[-1].data)[self.signal]

        return ctx.expect_number(check, f"{self.message}.{self.signal}", read)

    @classmethod
    def text(cls, a):
        from_on = " after power on" if a.get("since") == "power_on" else ""
        if a.get("signal"):
            what = f"Watch {a['message']}.{a['signal']}"
            return what, f"{limits(a)}{timing(a)}{from_on}"
        return f"Wait for {a['message']}", f"Received{timing(a)}{from_on}"


@step("can.silent")
class CanSilent(_Bus):
    """Checks that the ECU sends nothing"""

    within: Duration = Field("0ms", validate_default=True, description="Until it has stopped")
    holds: Duration = Field(description="How long it must stay silent")

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        while True:
            now = time.monotonic()
            last = channel.last_seen()
            if now - max(last, start) >= self.holds:
                return f"silent since {format_duration(round(max(0.0, last - start), 3))}"
            if last > start + self.within:
                raise CheckFailed(
                    f"the ECU still sends after {format_duration(round(last - start, 3))}"
                )
            ctx.sleep(0.005)

    @classmethod
    def text(cls, a):
        return "Watch the messages of the ECU", f"None for {a['holds']}" + (
            f", starting within {a['within']}" if a.get("within") else ""
        )


@step("can.cycle")
class CanCycle(_Receives):
    """Measures the cycle time and checks the length of a message"""

    cycle: Duration
    tolerance: float = Field(0.1, description="Of the mean cycle time: 0.1 is 10 %", gt=0, lt=1)
    frames: int = Field(20, ge=3, le=1000)

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        end = start + self.cycle * (self.frames + 2) * 2 + 0.5
        while len(frames := channel.frames(self.message, start)) < self.frames:
            if time.monotonic() > end:
                raise CheckFailed(
                    f"{self.message}: only {len(frames)} of {self.frames} frames in "
                    f"{format_duration(round(end - start, 3))}"
                )
            ctx.sleep(0.005)
        for frame in frames:
            channel.decode(self.message, frame.data)
        mean, shortest, longest = channel.cycle(frames)
        measured = (
            f"mean {mean * 1000:.1f} ms, {shortest * 1000:.1f} to {longest * 1000:.1f} ms, "
            f"{len(frames[-1].data)} bytes"
        )
        begin = frames[0].time
        gaps = [
            (b.time - begin, (b.time - a.time) * 1000)
            for a, b in zip(frames, frames[1:], strict=False)
        ]
        cycle, margin = self.cycle * 1000, self.cycle * self.tolerance * 1000
        name = f"{self.message}: cycle time"
        ctx.measure(name, mean * 1000, "ms", cycle - margin, cycle + margin, gaps)
        ctx.measure(f"{name}, longest", longest * 1000, "ms")
        if abs(mean - self.cycle) > self.cycle * self.tolerance:
            raise CheckFailed(
                f"{self.message}: {measured}. Expected a mean of {cycle - margin:g} to "
                f"{cycle + margin:g} ms"
            )
        return measured

    @classmethod
    def text(cls, a):
        tolerance = a.get("tolerance", 0.1)
        percent = f"{tolerance:.0%}" if isinstance(tolerance, float) else tolerance
        return (
            f"Record {a.get('frames', 20)} frames of {a['message']}",
            f"Mean cycle time {a['cycle']} ± {percent}, and the length of the database",
        )


@step("can.gap")
class CanGap(_Receives):
    """Checks the longest pause of a message since the first step of the test, also while other
    steps were running. So it finds an ECU that has started again for a moment."""

    max: Duration = Field(description="Longer than the cycle time and shorter than a start")

    def run(self, ctx: Context):
        longest = self.channel(ctx).longest_pause(self.message, ctx.begun_at) * 1000
        ctx.measure(f"{self.message}: longest pause", longest, "ms", high=self.max * 1000)
        if longest > self.max * 1000:
            raise CheckFailed(
                f"{self.message} was missing for {longest:.0f} ms, at most "
                f"{self.max * 1000:.0f} ms are allowed"
            )
        return f"at most {longest:.0f} ms without it"

    @classmethod
    def text(cls, a):
        return (
            f"Look back at {a['message']} since the first step",
            f"Never missing for longer than {a['max']}",
        )


@step("can.protection")
class CanProtection(_Receives):
    """Checks the end-to-end protection of a message: checksum, counter, data ID and length"""

    frames: int = Field(20, ge=2, le=1000)

    def check(self, project, databases):
        super().check(project, databases)
        database = databases[self.bus_name(project)]
        if self.message not in database.protection:
            raise SpecError(f"{self.message} has no `protection` in the project")

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        while len(frames := channel.frames(self.message, start)) < self.frames:
            if time.monotonic() - start > 10 + self.frames:
                raise CheckFailed(f"{self.message}: only {len(frames)} frames")
            ctx.sleep(0.005)
        definition = channel.database.message(self.message)
        channel.database.verify(definition, [f.data for f in frames])
        return f"{len(frames)} frames are correct"

    @classmethod
    def text(cls, a):
        return (
            f"Record {a.get('frames', 20)} frames of {a['message']}",
            "Every protection is correct, and the counter goes up by one",
        )


@step("can.load")
class CanLoad(_Bus):
    """Measures how busy the bus is: with every stuff bit, and with the messages of this PC"""

    max: float = Field(gt=0, le=100, description="%")
    time: Duration = Field("2s", validate_default=True)
    slow = True

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        channel.start_load()
        try:
            ctx.sleep(self.time)
        finally:
            busy, ecu = channel.end_load()
            took = time.monotonic() - start
        whole, own = busy / took * 100, ecu / took * 100
        name = self.bus_name(ctx.project)
        ctx.measure(f"{name}: bus load", whole, "%", high=self.max)
        ctx.measure(f"{name}: bus load by the ECU", own, "%")
        measured = f"{whole:.1f} %, of which {own:.1f} % by the ECU"
        if whole > self.max:
            raise CheckFailed(f"{measured}. Expected at most {self.max:g} %")
        return measured

    @classmethod
    def text(cls, a):
        return f"Measure the bus load for {a.get('time', '2s')}", f"At most {a['max']} %"


@step("can.errors")
class CanErrors(_Bus):
    """Counts the error frames on the bus. They come from a wrong bit rate or sample point, a bad
    cable or a missing resistor, and the messages can look right all the same."""

    time: Duration = Field("2s", validate_default=True)
    max: int = Field(0, ge=0, description="So many are allowed")
    slow = True

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        ctx.sleep(self.time)
        found = channel.errors(start)
        ctx.measure(f"{channel.name}: error frames", found, high=self.max)
        if found > self.max:
            raise CheckFailed(f"{found} error frames. Expected at most {self.max}")
        return f"{found} error frames"

    @classmethod
    def text(cls, a):
        most = a.get("max", 0)
        expected = f"At most {most} error frames" if most else "No error frame"
        return f"Watch the bus for {a.get('time', '2s')}", expected


@step("can.unknown")
class CanUnknown(_Bus):
    """Checks that the ECU sends only messages that the database gives it. Answers of the diagnosis
    are allowed."""

    time: Duration = Field("2s", validate_default=True)
    allowed: list[CanId] = Field([], description="More IDs, such as those of XCP")
    slow = True

    def run(self, ctx: Context):
        channel, start = self.channel(ctx), time.monotonic()
        if not channel.database:
            raise NotSetUp(f"{channel.name} has no database")
        ctx.sleep(self.time)
        uds = ctx.project.uds
        known = {m.frame_id for m in channel.database.sent} | set(self.allowed)
        known |= {uds.response_id} if uds else set()
        found = channel.received_ids(start)
        wrong = []
        for can_id in sorted(set(found) - known):
            name, _ = channel.database.describe(can_id, b"")
            wrong.append(f"{hexa(can_id, 3)}{f' ({name} of another ECU)' if name else ''}")
        ctx.measure(f"{channel.name}: unknown IDs", len(wrong), high=0)
        if wrong:
            raise CheckFailed(f"the ECU sends {', '.join(wrong)}, which is not in the database")
        return f"{len(found)} IDs, all of them are known"

    @classmethod
    def text(cls, a):
        return f"Watch all messages of the ECU for {a.get('time', '2s')}", "All are in the database"


@step("can.restart")
class CanRestart(_Bus):
    """Restarts the CAN interface of the PC, which also sees a short circuit of the bus"""

    def run(self, ctx: Context):
        self.channel(ctx).restart()

    @classmethod
    def text(cls, a):
        return "Restart the CAN interface of the bench", ""
