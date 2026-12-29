"""All requests to the server."""

import ssl
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

import httpx

LEASE_TIMEOUT = 40.0  # the server keeps the request open while there is nothing to do


class Offline(Exception):
    """The server does not answer. Try again later."""


class Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def proxy_for(server: str) -> str | None:
    """The proxy of the variables, or else of the Windows settings. httpx also finds it, but it does
    not know the exceptions of Windows, and sends even localhost to it."""
    address = urlsplit(server)
    host = address.hostname or ""
    if host in ("localhost", "::1") or host.startswith("127.") or proxy_bypass(host):
        return None
    proxies = getproxies()
    proxy = proxies.get(address.scheme) or proxies.get("all")
    return proxy if not proxy or "://" in proxy else f"http://{proxy}"


def _check(response: httpx.Response) -> None:
    if response.status_code >= 500 or response.status_code == 429:  # it may work again later
        raise Offline(f"status {response.status_code}")
    if response.is_redirect:
        place = response.headers.get("location", "another address")
        raise Refused(response.status_code, f"the server is now at {place}. Register again")


class Client:
    def __init__(self, server: str, token: str = "") -> None:
        # The certificates of Windows, where the company adds its own
        verify = ssl.create_default_context() if server.startswith("https") else True
        self._http = httpx.Client(
            base_url=f"{server.rstrip('/')}/api/v1/agent",
            timeout=30,
            verify=verify,
            proxy=proxy_for(server),
            trust_env=False,
        )
        self._token = token

    def _call(self, method: str, path: str, token: str = "", **options) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token or self._token}"}
        try:
            response = self._http.request(method, path, headers=headers, **options)
        except httpx.TransportError as error:
            raise Offline(f"{type(error).__name__}: {error}") from error
        _check(response)
        if response.is_error:
            try:
                message = str(response.json()["detail"])
            except ValueError, KeyError, TypeError:
                message = f"status {response.status_code}"
            raise Refused(response.status_code, message)
        return response

    def register(self, token: str, system: str) -> dict[str, Any]:
        return self._call("POST", "/register", token=token, json={"system": system}).json()

    def lease(self, info: dict[str, Any]) -> dict[str, Any] | None:
        """The next run, or None after some time without one"""
        response = self._call("POST", "/lease", json=info, timeout=LEASE_TIMEOUT)
        return response.json() if response.status_code == 200 else None

    def events(self, run: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
        """Also says that the run is alive. The answer has the last number that the server knows,
        whether to cancel, and the answers of people."""
        path = f"/runs/{run['run']}/events"
        return self._call("POST", path, run["token"], json={"events": events}).json()

    def download(self, run: dict[str, Any], what: str, target: Path) -> None:
        part = target.with_name(target.name + ".part")
        headers = {"Authorization": f"Bearer {run['token']}"}
        path = f"/runs/{run['run']}/{what}"
        try:
            with self._http.stream("GET", path, headers=headers, timeout=120) as response:
                _check(response)
                if response.is_error:
                    raise Refused(response.status_code, f"{what}: status {response.status_code}")
                with part.open("wb") as file:
                    for chunk in response.iter_bytes(1 << 20):
                        file.write(chunk)
        except httpx.TransportError as error:
            raise Offline(f"{type(error).__name__}: {error}") from error
        part.replace(target)

    def upload(self, run: dict[str, Any], file: Path) -> None:
        with file.open("rb") as content:
            path = f"/runs/{run['run']}/files/{file.name}"
            self._call("PUT", path, run["token"], content=content, timeout=600)

    def finish(self, run: dict[str, Any], result: dict[str, Any]) -> None:
        self._call("POST", f"/runs/{run['run']}/finish", run["token"], json=result, timeout=60)

    def close(self) -> None:
        self._http.close()
