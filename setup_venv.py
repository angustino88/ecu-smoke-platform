"""Creates or updates the environment of a bench PC in `.venv`, with the versions of `uv.lock`.

    python setup_venv.py
    python setup_venv.py --proxy http://proxy.example.com:8080

Any Python from 3.8 on can start it. It installs uv if that is missing, and uv finds or downloads
Python 3.14. Without `--proxy`, the variable HTTPS_PROXY counts, if there is one.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = "3.14"


def environment(proxy: str | None) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)  # not that of another project
    env["UV_PROJECT_ENVIRONMENT"] = str(VENV)
    env.setdefault("UV_SYSTEM_CERTS", "1")  # a company proxy often has its own certificate
    if proxy:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env[name] = proxy
    return env


def uv_command(env: dict[str, str]) -> list[str]:
    if executable := shutil.which("uv"):
        return [executable]
    if importlib.util.find_spec("uv") is None:
        print("Installing uv ...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "uv"], env=env, check=True)
    return [sys.executable, "-m", "uv"]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--proxy", help="address of the proxy, with http:// before it")
    parser.add_argument("--dev", action="store_true", help="also installs the tools for the tests")
    parser.add_argument("--recreate", action="store_true", help="begins with an empty .venv")
    args = parser.parse_args()
    if args.proxy and "://" not in args.proxy:
        parser.error("write the proxy with http:// before it")
    env = environment(args.proxy)
    extras = ["--extra", "bench"] + (["--extra", "dev"] if args.dev else [])
    try:
        uv = uv_command(env)
        if args.recreate:
            subprocess.run(
                [*uv, "venv", "--clear", "--python", PYTHON, str(VENV)], env=env, check=True
            )
        subprocess.run(
            [*uv, "sync", "--python", PYTHON, "--all-packages", "--frozen", *extras],
            cwd=ROOT,
            env=env,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        reason = error if isinstance(error, OSError) else "The reason is in the lines above."
        print(f"Error: {reason}", file=sys.stderr)
        if not (args.proxy or env.get("HTTPS_PROXY") or env.get("https_proxy")):
            print(
                "Behind a company proxy: python setup_venv.py --proxy http://...", file=sys.stderr
            )
        return 1
    agent = r".\ecu-smoke-agent" if os.name == "nt" else ".venv/bin/ecu-smoke-agent"
    print(f"Ready in {VENV}\nStart the agent with: {agent} run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
