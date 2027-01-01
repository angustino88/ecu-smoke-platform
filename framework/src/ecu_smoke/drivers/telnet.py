"""Talks to a device that expects a Telnet client, such as the LAN interface of Toellner.

A plain socket is not enough for them: before and between the answers they send options of Telnet
(RFC 854), and some wait for the type of the terminal. Python has no `telnetlib` since 3.13.
"""

import socket
import time

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
TERMINAL_TYPE = 24
IS = 0
QUIET = 0.3  # s. The greeting and the options of the start are over then


class Telnet:
    """The same methods as a resource of pyvisa. Raises OSError."""

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self._timeout = timeout
        self._socket = socket.create_connection((host, port), timeout)
        # Otherwise each command waits about 40 ms for the one before.
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._raw = bytearray()  # received, but not yet understood
        self._text = bytearray()
        end = time.monotonic() + timeout
        while self._receive(QUIET) and time.monotonic() < end:
            pass

    def write(self, text: str) -> None:
        self._socket.settimeout(self._timeout)
        self._socket.sendall(text.encode("ascii") + b"\n")

    def query(self, text: str) -> str:
        """The next line that is not empty. Older text, such as a greeting, does not count."""
        self._receive(0)
        self._text.clear()
        self.write(text)
        end = time.monotonic() + self._timeout
        while True:
            line, found, rest = self._text.partition(b"\n")
            if found:
                self._text = rest
                if answer := line.decode("ascii", errors="replace").strip():
                    return answer
            elif (left := end - time.monotonic()) <= 0:
                raise TimeoutError(f"no answer to {text}")
            else:
                self._receive(left)

    def close(self) -> None:
        self._socket.close()

    def _receive(self, timeout: float) -> bool:
        """Whether something came. Waits for the first bytes only."""
        came = False
        self._socket.settimeout(timeout)
        try:
            while data := self._socket.recv(4096):
                came = True
                self._raw += data
                self._understand()
                self._socket.settimeout(0)
        except BlockingIOError, TimeoutError:
            return came
        raise ConnectionError("the device has closed the connection")

    def _understand(self) -> None:
        """Moves the text out of `_raw` and answers the options. Half of a command stays there."""
        raw = self._raw
        while raw:
            if raw[0] != IAC:
                end = raw.find(IAC)
                end = len(raw) if end < 0 else end
                self._text += raw[:end]
                del raw[:end]
            elif len(raw) < 2:
                return
            elif raw[1] == IAC:  # the byte 255 itself
                self._text.append(IAC)
                del raw[:2]
            elif raw[1] == SB:
                end = raw.find(bytes([IAC, SE]))
                if end < 0:
                    return
                if raw[2] == TERMINAL_TYPE:
                    self._reply(SB, TERMINAL_TYPE, IS, *b"DEC-VT100", IAC, SE)
                del raw[: end + 2]
            elif raw[1] in (DO, DONT, WILL, WONT):
                if len(raw) < 3:
                    return
                if raw[1] == DO:
                    self._reply(WILL if raw[2] == TERMINAL_TYPE else WONT, raw[2])
                elif raw[1] == WILL:
                    self._reply(DONT, raw[2])
                del raw[:3]
            else:
                del raw[:2]

    def _reply(self, *command: int) -> None:
        self._socket.settimeout(self._timeout)
        self._socket.sendall(bytes([IAC, *command]))
