"""UDS server of the simulated ECU: takes the bytes of a request and returns those of the answer."""

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ecu_smoke.simulation.ecu import SimulatedEcu

DEFAULT, PROGRAMMING, EXTENDED = 1, 2, 3
SUPPRESSED_WHEN_FUNCTIONAL = {0x11, 0x12, 0x31, 0x7E, 0x7F}
# Services that need a session other than the default one
EXTENDED_ONLY = {0x27, 0x28, 0x2E, 0x2F, 0x31, 0x85}
SUBFUNCTIONS = {
    0x10: {1, 2, 3},
    0x11: {1, 3},
    0x19: {0x01, 0x02, 0x04, 0x0A},
    0x28: {0, 1, 2, 3},
    0x31: {1, 2, 3},
    0x3E: {0},
    0x85: {1, 2},
}


class Refused(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


class UdsServer:
    def __init__(self, ecu: SimulatedEcu) -> None:
        self.ecu = ecu
        self.wrong_keys = 0  # survive a reset, as in a real ECU
        self.locked_until = 0.0
        self.reset()

    def reset(self) -> None:
        self.session = DEFAULT
        self.last_request = time.monotonic()
        self.reset_after_answer = False
        self._leave_session()

    def _leave_session(self) -> None:
        self.level = 0
        self.seed: tuple[int, bytes] | None = None
        self.controlled: set[int] = set()
        self.ecu.sending = True
        self.ecu.memory.recording = True

    def tick(self) -> None:
        expired = time.monotonic() - self.last_request > self.ecu.config.s3
        if self.session != DEFAULT and expired and not self.ecu.broken("no-session-timeout"):
            self.session = DEFAULT
            self._leave_session()

    def handle(self, request: bytes, functional: bool, pending) -> bytes | None:
        self.last_request = time.monotonic()
        service = request[0]
        handler = getattr(self, f"_service_{service:02x}", None)
        try:
            if not handler:
                raise Refused(0x11)
            if service in EXTENDED_ONLY and self.session == DEFAULT:
                raise Refused(0x7F)
            quiet = False
            if service in SUBFUNCTIONS:
                if len(request) < 2:
                    raise Refused(0x13)
                quiet = bool(request[1] & 0x80)
                request = bytes([service, request[1] & 0x7F]) + request[2:]
                if request[1] not in SUBFUNCTIONS[service]:
                    raise Refused(0x12)
            answer = handler(request, pending)
            return None if quiet else bytes([service + 0x40]) + answer
        except Refused as refused:
            silent = functional and refused.code in SUPPRESSED_WHEN_FUNCTIONAL
            if silent and not self.ecu.broken("answers-functional"):
                return None
            return bytes([0x7F, service, refused.code])
        finally:
            self.last_request = time.monotonic()

    @staticmethod
    def _length(request: bytes, least: int, most: int | None = None) -> None:
        if not least <= len(request) <= (least if most is None else most):
            raise Refused(0x13)

    def _service_10(self, request: bytes, _) -> bytes:
        self._length(request, 2)
        if self.session != DEFAULT or request[1] != self.session:
            level = self.level
            self._leave_session()
            if self.ecu.broken("keeps-security"):
                self.level = level
        self.session = request[1]
        p2, star = round(self.ecu.config.p2 * 1000), 500
        return bytes([self.session]) + p2.to_bytes(2) + star.to_bytes(2)

    def _service_11(self, request: bytes, _) -> bytes:
        self._length(request, 2)
        self.reset_after_answer = True
        return request[1:2]

    def _service_14(self, request: bytes, _) -> bytes:
        self._length(request, 4)
        if not self.ecu.memory.clear(int.from_bytes(request[1:4])):
            raise Refused(0x31)
        return b""

    def _service_19(self, request: bytes, _) -> bytes:
        kind, memory = request[1], self.ecu.memory
        if kind == 0x04:
            self._length(request, 6)
            dtc = int.from_bytes(request[2:5])
            if dtc not in memory.events:
                raise Refused(0x31)
            event = memory.events[dtc]
            head = bytes([4]) + request[2:5] + bytes([event.status])
            if not event.frame:
                return head
            rows = b"".join(did.to_bytes(2) + data for did, data in event.frame)
            return head + bytes([1, len(event.frame)]) + rows
        self._length(request, 2 if kind == 0x0A else 3)
        if kind == 0x0A:
            found = [(d, e.status) for d, e in memory.events.items()]
        else:
            found = memory.with_status(request[2])
        if kind == 0x01:
            return b"\x01\xff\x01" + len(found).to_bytes(2)
        return bytes([kind, 0xFF]) + b"".join(d.to_bytes(3) + bytes([s]) for d, s in found)

    def _identifier(self, did: int):
        found = self.ecu.config.identifiers.get(did)
        if not found:
            raise Refused(0x31)
        return found

    def _service_22(self, request: bytes, _) -> bytes:
        if len(request) < 3 or len(request) % 2 == 0:
            raise Refused(0x13)
        answer = b""
        for place in range(1, len(request), 2):
            did = int.from_bytes(request[place : place + 2])
            if did == 0xF186:
                answer += b"\xf1\x86" + bytes([self.session])
                continue
            self._identifier(did)
            answer += request[place : place + 2] + self.ecu.read_identifier(did)
        return answer

    def _service_2e(self, request: bytes, _) -> bytes:
        self._length(request, 4, 4095)
        did = int.from_bytes(request[1:3])
        identifier = self._identifier(did)
        if not identifier.writable:
            raise Refused(0x31)
        if self.level < identifier.level and not self.ecu.broken("write-without-security"):
            raise Refused(0x33)
        if len(request) - 3 != len(self.ecu.read_identifier(did)):
            raise Refused(0x13)
        self.ecu.stored[did] = request[3:]
        return request[1:3]

    def _service_27(self, request: bytes, _) -> bytes:
        if len(request) < 2:
            raise Refused(0x13)
        kind = request[1]
        if kind not in (1, 2):
            raise Refused(0x12)
        now = time.monotonic()
        if kind == 1:
            self._length(request, 2)
            if now < self.locked_until:
                raise Refused(0x37)
            seed = bytes(4) if self.level == 1 else (int(now * 1000) | 1 << 24).to_bytes(8)[-4:]
            self.seed = (1, seed)
            return bytes([1]) + seed
        self._length(request, 6)
        if not self.seed:
            raise Refused(0x24)
        seed, self.seed = self.seed[1], None
        if request[2:] != bytes(b ^ self.ecu.config.key for b in seed):
            self.wrong_keys += 1
            if self.wrong_keys >= self.ecu.config.attempts:
                self.wrong_keys = 0
                if not self.ecu.broken("no-lock-time"):
                    self.locked_until = now + self.ecu.config.lock_time
                raise Refused(0x36)
            raise Refused(0x35)
        self.wrong_keys, self.level = 0, 1
        return bytes([2])

    def _service_28(self, request: bytes, _) -> bytes:
        self._length(request, 3)
        self.ecu.sending = request[1] in (0, 2)
        return request[1:2]

    def _service_2f(self, request: bytes, _) -> bytes:
        self._length(request, 4, 5)
        did = int.from_bytes(request[1:3])
        if did not in self.ecu.config.outputs:
            raise Refused(0x31)
        if request[3] == 0:
            if not self.ecu.broken("stuck-output"):
                self.controlled.discard(did)
        elif request[3] == 3 and len(request) == 5:
            self.controlled.add(did)
            self.ecu.variables[self.ecu.config.outputs[did]] = request[4]
        else:
            raise Refused(0x31)
        return request[1:4] + bytes([int(self.ecu.variables[self.ecu.config.outputs[did]])])

    def _service_31(self, request: bytes, pending) -> bytes:
        self._length(request, 4, 4095)
        routine = self.ecu.config.routines.get(int.from_bytes(request[2:4]))
        if not routine:
            raise Refused(0x31)
        if routine.duration > self.ecu.config.p2:
            pending()
        time.sleep(routine.duration)
        return request[1:4] + routine.result

    def _service_3e(self, request: bytes, _) -> bytes:
        self._length(request, 2)
        return b"\x00"

    def _service_85(self, request: bytes, _) -> bytes:
        self._length(request, 2)
        self.ecu.memory.recording = request[1] == 1
        return request[1:2]
