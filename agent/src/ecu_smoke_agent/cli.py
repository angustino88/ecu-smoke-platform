"""Command `ecu-smoke-agent`"""

import argparse
import json
import logging
import os
import platform
import signal
import sys
import threading
from pathlib import Path

from ecu_smoke_agent.client import Client, Offline, Refused
from ecu_smoke_agent.service import Agent


def _home() -> Path:
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base) / "ecu-smoke-agent" if base else Path.home() / ".ecu-smoke-agent"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ecu-smoke-agent", description=__doc__)
    parser.add_argument("--home", type=Path, default=_home(), help="folder for files of the agent")
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register", help="connects this PC with a bench, only once")
    register.add_argument("--server", required=True, help="address, such as https://smoke.example")
    register.add_argument("--token", required=True, help="from the page of the bench")
    commands.add_parser("run", help="waits for runs until it is stopped")
    args = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = args.home / "agent.json"
    try:
        if args.command == "register":
            answer = Client(args.server).register(args.token, platform.system())
            args.home.mkdir(parents=True, exist_ok=True)
            settings.touch(mode=0o600)
            settings.write_text(json.dumps({"server": args.server, "token": answer["token"]}))
            print(f"This PC now runs the tests of bench {answer['bench']}")
            return 0
        if not settings.exists():
            print("Register this PC first: ecu-smoke-agent register", file=sys.stderr)
            return 2
        config = json.loads(settings.read_text())
        stop = threading.Event()
        for name in (signal.SIGINT, signal.SIGTERM):
            signal.signal(name, lambda *_: stop.set())
        Agent(Client(config["server"], config["token"]), args.home, stop).loop()
        return 0
    except (Refused, Offline) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
