"""Commands and files on another computer over SSH, as people do it by hand with MobaXterm."""

import os
import time
from pathlib import Path

from ecu_smoke.drivers.base import DeviceConfig, RemoteHost, driver
from ecu_smoke.errors import BenchError


class SshConfig(DeviceConfig):
    host: str
    port: int = 22
    user: str
    key_file: str | None = None
    password_variable: str | None = None  # name of an environment variable, never the password
    known_hosts: str | None = None  # empty: the file of the Windows user


@driver("ssh")
class Ssh(RemoteHost):
    Config = SshConfig

    def connect(self) -> None:
        try:
            import paramiko
        except ImportError as error:
            raise BenchError("SSH needs: pip install ecu-smoke[ssh]") from error
        self._failure = paramiko.SSHException, OSError
        password = None
        if self.config.password_variable:
            password = os.environ.get(self.config.password_variable)
            if not password:
                raise BenchError(f"{self.name}: {self.config.password_variable} is not set")
        self._client = paramiko.SSHClient()
        self._client.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            if self.config.known_hosts:
                self._client.load_host_keys(str(self.folder / self.config.known_hosts))
            else:
                self._client.load_system_host_keys()
            self._client.connect(
                self.config.host,
                self.config.port,
                self.config.user,
                password=password,
                key_filename=self.config.key_file,
                timeout=10,
            )
        except self._failure as error:
            raise BenchError(
                f"{self.name}: cannot connect to {self.config.host}: {error}"
            ) from error

    def identify(self) -> str:
        return (
            f"{self.config.user}@{self.config.host}: {self.run('uname -a || ver', 10)[1].strip()}"
        )

    def run(self, command: str, timeout: float) -> tuple[int, str]:
        """The exit code, and what the command has written."""
        output = bytearray()
        end = time.monotonic() + timeout
        try:
            channel = self._client.get_transport().open_session(timeout=10)
            channel.set_combine_stderr(True)
            channel.exec_command(command)
            while not (channel.exit_status_ready() and not channel.recv_ready()):
                if channel.recv_ready():
                    output += channel.recv(65536)
                elif time.monotonic() > end:
                    channel.close()
                    raise BenchError(f"{self.name}: {command} did not end within {timeout:g} s")
                else:
                    time.sleep(0.02)
            while chunk := channel.recv(65536):
                output += chunk
            return channel.recv_exit_status(), output.decode(errors="replace")
        except self._failure as error:
            raise BenchError(f"{self.name}: {command}: {error}") from error

    def upload(self, local: Path, remote: str) -> None:
        try:
            with self._client.open_sftp() as sftp:
                sftp.put(str(local), remote)
        except self._failure as error:
            raise BenchError(f"{self.name}: cannot upload {local.name}: {error}") from error

    def close(self) -> None:
        if hasattr(self, "_client"):
            self._client.close()
