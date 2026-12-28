"""Command `ecu-smoke`"""

import argparse
import json
import logging
import signal
import sys
import threading
from datetime import datetime
from pathlib import Path

from ecu_smoke.errors import SmokeError

WRONG_FILES = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ecu-smoke", description="Tests ECU software on a bench")
    parser.add_argument("-v", "--verbose", action="store_true", help="show what the bench does")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, text: str, *groups: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text, description=text)
        if "tests" in groups:
            command.add_argument(
                "-t", "--tests", type=Path, action="append", default=[], help="folder with tests"
            )
        if "project" in groups:
            command.add_argument("-p", "--project", type=Path, required=True, help="project.yaml")
        if "bench" in groups:
            command.add_argument(
                "-b", "--bench", type=Path, required="run" in groups, help="bench file"
            )
        if "choice" in groups:
            command.add_argument("--level", choices=["smoke", "full"], default="full")
            command.add_argument("only", nargs="*", help="components or test IDs. Empty: all")
        return command

    run = add("run", "Runs tests and writes a report", "tests", "project", "bench", "choice", "run")
    run.add_argument("-o", "--output", type=Path, help="folder for the report and the bus log")
    run.add_argument("--build", action="append", default=[], metavar="NAME=VALUE")
    run.add_argument("--defect", action="append", default=[], help="breaks the simulated ECU")
    add("validate", "Checks all files without a bench", "tests", "project", "bench", "choice")
    spec = add("spec", "Writes the test specification", "tests")
    spec.add_argument("-p", "--project", type=Path, help="also the tests of this project")
    spec.add_argument("-o", "--output", type=Path)
    add("check", "Asks every device of a bench who it is", "project", "bench", "run")
    steps = add("steps", "Lists all steps that a test can use")
    steps.add_argument("--markdown", action="store_true")
    schema = add("schema", "Writes the JSON schema of a file, for the help in an editor")
    schema.add_argument("kind", choices=["tests", "project", "bench", "steps"])
    return parser


def main(arguments: list[str] | None = None) -> int:
    args = _parser().parse_args(arguments)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s"
    )
    logging.getLogger("can").setLevel(logging.ERROR)
    logging.getLogger("isotp").setLevel(logging.ERROR)
    try:
        return globals()[f"_{args.command}"](args)
    except SmokeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return WRONG_FILES


def _load(args):
    from ecu_smoke.engine.plan import Planner
    from ecu_smoke.spec.files import load_bench, load_project, load_tests

    project = load_project(args.project)
    bench = load_bench(args.bench) if args.bench else None
    tests = load_tests(args.tests, project)
    build = dict(item.split("=", 1) for item in getattr(args, "build", []) if "=" in item)
    planned = Planner(tests, project, build).plan(bench, args.level, args.only)
    return project, bench, tests, build, planned


def _print_problems(planned) -> int:
    invalid = 0
    for item in planned:
        if item.status != "ready":
            invalid += item.status == "invalid"
            print(f"{item.status:11} {item.key}: {item.reason}")
    return invalid


def _validate(args) -> int:
    *_, planned = _load(args)
    invalid = _print_problems(planned)
    ready = sum(item.status == "ready" for item in planned)
    print(f"{ready} of {len(planned)} are ready to run, {invalid} are invalid")
    return WRONG_FILES if invalid else 0


def _run(args) -> int:
    from ecu_smoke.bench import Bench
    from ecu_smoke.engine.runner import Runner
    from ecu_smoke.report.html import write

    project, config, tests, build, planned = _load(args)
    if any(item.status == "invalid" for item in planned):
        _print_problems(planned)
        return WRONG_FILES
    stamp = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    output = args.output or Path("results") / f"{project.project}_{stamp}"
    output.mkdir(parents=True, exist_ok=True)
    bench = Bench(config, project, output)
    if args.defect:
        bench.break_simulation(args.defect)

    cancel = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: cancel.set())

    def show(kind, data):
        if kind == "test_finished":
            reason = f"  {data['reason']}" if data["reason"] else ""
            print(f"{data['verdict']:11} {data['test']}  {data['title']}{reason}", flush=True)

    result = Runner(bench, tests, build, cancel, show).run(planned)
    report = write(result, output)
    counts = ", ".join(f"{number} {verdict}" for verdict, number in result.counts().items())
    if result.problem:
        print(f"Error: {result.problem}")
    print(f"\n{result.verdict.upper()}: {counts} in {result.duration:.1f} s\nReport: {report}")
    return 0 if result.verdict == "passed" else 1


def _spec(args) -> int:
    from ecu_smoke.report.spec import specification
    from ecu_smoke.spec.files import load_project, load_tests

    project = load_project(args.project) if args.project else None
    _write(specification(load_tests(args.tests, project)), args.output)
    return 0


def _write(text: str, output: Path | None) -> None:
    if output:
        output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


def _check(args) -> int:
    from ecu_smoke.bench import Bench

    found = Bench.open(args.bench, args.project).check()
    for name, text, works in found:
        print(f"{'ok' if works else 'FAILED':7} {name}: {text}")
    return 0 if all(works for *_, works in found) else 1


def _steps(args) -> int:
    from ecu_smoke.report.spec import step_reference
    from ecu_smoke.steps import steps

    if args.markdown:
        print(step_reference(), end="")
    else:
        for name, cls in sorted(steps().items()):
            print(f"{name:18} {' '.join((cls.__doc__ or '').split())}")
    return 0


def _schema(args) -> int:
    from ecu_smoke.spec.models import BenchConfig, Project, TestFile
    from ecu_smoke.steps import steps

    if args.kind == "steps":
        found = {name: cls.model_json_schema() for name, cls in steps().items()}
    else:
        model = {"tests": TestFile, "project": Project, "bench": BenchConfig}[args.kind]
        found = model.model_json_schema()
    print(json.dumps(found, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
