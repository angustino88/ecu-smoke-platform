"""Runs a program on the bench PC and ends everything that it has started when time is up."""

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from ecu_smoke.errors import BenchError, Canceled


def end_tree(process: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGKILL)


def run_command(
    arguments: list[str],
    timeout: float,
    folder: Path | None = None,
    cancel: threading.Event | None = None,
) -> tuple[int, str]:
    """The exit code and the output. Without a shell, so an argument is never read as a command."""
    try:
        process = subprocess.Popen(
            arguments,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=sys.platform != "win32",
        )
    except OSError as error:
        raise BenchError(f"cannot start {arguments[0]}: {error}") from error

    output = bytearray()
    pipe = process.stdout
    assert pipe is not None  # because of PIPE
    reader = threading.Thread(target=lambda: output.extend(pipe.read()), daemon=True)
    reader.start()
    end = time.monotonic() + timeout
    while process.poll() is None:
        canceled = cancel is not None and cancel.is_set()
        if canceled or time.monotonic() > end:
            end_tree(process)
            process.wait()
            reader.join(2)
            if canceled:
                raise Canceled(f"{arguments[0]} was stopped")
            tail = output.decode(errors="replace")[-500:]
            raise BenchError(f"{arguments[0]} did not end within {timeout:g} s. Output: {tail}")
        time.sleep(0.02)
    reader.join(2)
    return process.returncode, output.decode(errors="replace")
