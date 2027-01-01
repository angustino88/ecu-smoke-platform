"""Sends UDS requests and measures the response time.

Works with bytes, so a test can also send what a normal client would refuse to send. isotp does the
transport, and udsoncan the names of the response codes.
"""

import threading
import time
from dataclasses import dataclass

import isotp
import udsoncan

from ecu_smoke.can.channel import CanChannel
from ecu_smoke.errors import CheckFailed, SpecError
from ecu_smoke.spec.models import UdsConfig

NEGATIVE, PENDING = 0x7F, 0x78


def code_name(code: int) -> str:
    return f"0x{code:02X} {udsoncan.Response.Code.get_name(code) or 'unknown code'}"


@dataclass(frozen=True)
class Response:
    data: bytes
    first: float  # seconds until the first answer, also if it only said "pending"
    last: float  # seconds from the last "pending" to the answer
    pending: int  # how many times the ECU has asked for more time

    @property
    def code(self) -> int | None:
        """The negative response code. None for a positive answer."""
        return self.data[2] if len(self.data) == 3 and self.data[0] == NEGATIVE else None

    def __str__(self) -> str:
        text = self.data.hex(" ").upper()
        return f"{text} ({code_name(self.code)})" if self.code is not None else text


class UdsClient:
    def __init__(self, channel: CanChannel, config: UdsConfig) -> None:
        self.config = config
        self._channel = channel
        self._lock = threading.RLock()
        self._alive_stop = threading.Event()
        self._alive: threading.Thread | None = None
        self._stack = self._new_stack()
        channel.on_restart.append(self._restart)

    def _new_stack(self) -> isotp.NotifierBasedCanStack:
        normal, extended = isotp.AddressingMode.Normal_11bits, isotp.AddressingMode.Normal_29bits
        address = isotp.Address(
            extended if self.config.extended_ids else normal,
            txid=self.config.request_id,
            rxid=self.config.response_id,
        )
        fd = self._channel.config.fd
        stack = isotp.NotifierBasedCanStack(
            self._channel.bus,
            self._channel.notifier,
            address=address,
            params={
                "tx_padding": self.config.padding,
                "can_fd": fd,
                "bitrate_switch": self._channel.config.switches_rate,
                "tx_data_length": 64 if fd else 8,
                "tx_data_min_length": 8 if self.config.padding is not None else None,
            },
        )
        stack.start()
        return stack

    def _restart(self) -> None:
        with self._lock:
            self._stack.stop()
            self._stack = self._new_stack()

    def request(
        self, data: bytes, functional: bool = False, timeout: float | None = None
    ) -> Response | None:
        """The answer, or None if there is none in time. The default time is P2 plus a margin."""
        if not data:
            raise SpecError("a request needs at least one byte")
        margin = self.config.transport_margin
        limit = self.config.p2 + margin if timeout is None else timeout
        with self._lock:
            self._stack.clear_rx_queue()
            start = asked = time.perf_counter()
            if functional:
                self._send_functional(data)
            else:
                self._stack.send(data)
            first, pending = None, 0
            while True:
                answer = self._stack.recv(block=True, timeout=limit)
                now = time.perf_counter()
                if answer is None:
                    if pending:
                        raise CheckFailed(
                            f"the ECU asked for more time after {data.hex(' ')}, but never answered"
                        )
                    return None
                data = bytes(answer)
                first = now - start if first is None else first
                if len(data) == 3 and data[0] == NEGATIVE and data[2] == PENDING:
                    pending, asked = pending + 1, now
                    limit = self.config.p2_star + margin
                    continue
                return Response(data, first, now - asked, pending)

    def _send_functional(self, data: bytes) -> None:
        if self.config.functional_id is None:
            raise SpecError("the project has no functional_id")
        if len(data) > 7:
            raise SpecError("a functional request has at most 7 bytes")
        frame = bytes([len(data)]) + data
        if self.config.padding is not None:
            frame = frame.ljust(8, bytes([self.config.padding]))
        self._channel.send(self.config.functional_id, frame, self.config.extended_ids)

    # ---- TesterPresent

    def keep_alive(self, active: bool) -> None:
        """Sends TesterPresent in the background, so that a slow step does not end the session."""
        if active and not self._alive:
            self._alive_stop.clear()
            self._alive = threading.Thread(target=self._send_alive, name="keep-alive", daemon=True)
            self._alive.start()
        elif not active and self._alive:
            self._alive_stop.set()
            self._alive.join()
            self._alive = None

    def _send_alive(self) -> None:
        while not self._alive_stop.wait(self.config.keep_alive):
            with self._lock:
                try:
                    self._stack.send(b"\x3e\x80")
                except OSError, RuntimeError:
                    return

    def close(self) -> None:
        self.keep_alive(False)
        self._stack.stop()


def positive(response: Response | None, request: bytes) -> bytes:
    """The answer without its first byte. Everything else is a failed check."""
    if response is None:
        raise CheckFailed(f"no answer to {request.hex(' ').upper()}")
    if response.data[0] != request[0] + 0x40:
        raise CheckFailed(f"{request.hex(' ').upper()} was answered with {response}")
    return response.data[1:]
