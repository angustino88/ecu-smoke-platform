"""Command `ecu-smoke`"""

import argparse
import getpass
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
            command.add_argument(
                "only", nargs="*", help="components, test IDs or tag:NAME. Empty: all"
            )
        return command

    run = add("run", "Runs tests and writes a report", "tests", "project", "bench", "choice", "run")
    run.add_argument("-o", "--output", type=Path, help="folder for the report and the bus log")
    run.add_argument("--build", action="append", default=[], metavar="NAME=VALUE")
    run.add_argument("--defect", action="append", default=[], help="breaks the simulated ECU")
    run.add_argument(
        "--repeat",
        type=int,
        default=1,
        metavar="N",
        help="N runs, to find tests that are not stable",
    )
    gate = "ends with 1 if the run does not meet the release criteria of the project"
    run.add_argument("--release", action="store_true", help=gate)
    pipeline = add(
        "pipeline", "Runs a pipeline without the server", "tests", "project", "bench", "run"
    )
    pipeline.add_argument("file", type=Path, help="pipeline file")
    pipeline.add_argument("-o", "--output", type=Path, help="folder for the report and the bus log")
    pipeline.add_argument("--build", action="append", default=[], metavar="NAME=VALUE")
    pipeline.add_argument("--release", action="store_true", help=gate)
    pipeline.add_argument("--set", action="append", default=[], metavar="VARIABLE=VALUE")
    add("validate", "Checks all files without a bench", "tests", "project", "bench", "choice")
    explain = add(
        "explain", "Shows where each value and each change comes from", "tests", "project", "bench"
    )
    explain.add_argument("names", nargs="*", help="values, lists or test IDs. Empty: everything")
    spec = add("spec", "Writes the test specification", "tests")
    spec.add_argument("-p", "--project", type=Path, help="what really runs in this project")
    spec.add_argument("-o", "--output", type=Path, help="file.md, or file.html to print or send")
    lint = add("lint", "Checks the quality of the test cases, as in a review", "tests")
    lint.add_argument("-p", "--project", type=Path, help="also its own tests and references")
    lint.add_argument(
        "--ignore", action="append", default=[], metavar="RULE", help="leaves out a rule"
    )
    trace = add("trace", "Shows which test checks which requirement", "tests", "project", "bench")
    trace.add_argument("-r", "--result", type=Path, help="result.json of a run")
    trace.add_argument("-o", "--output", type=Path, help="file.md or file.csv")
    new = add("new", "Writes the first files of a project or of a layer", "tests")
    new.add_argument("kind", choices=["project", "layer"])
    new.add_argument("folder", type=Path, help="new folder. Its name is the name")
    new.add_argument("--layer", type=Path, action="append", default=[], help="of the new project")
    check = add(
        "check", "Asks every device of a bench who it is", "tests", "project", "bench", "run"
    )
    check.add_argument("-o", "--output", type=Path, help="folder for the report of --self-test")
    check.add_argument(
        "--self-test", action="store_true", help="also runs the steps `self_test` of the bench file"
    )
    add("scan", "Lists what is connected to this PC, with the settings for a bench file")
    e2e = add("e2e", "Lists the E2E profiles, or checks the protection of a project with frames")
    e2e.add_argument("-p", "--project", type=Path, help="lists its protected messages")
    e2e.add_argument("message", nargs="?", help="name of a protected message")
    e2e.add_argument("frames", nargs="*", metavar="FRAME", help='bytes from a log: "CC 00 00 …"')
    steps = add("steps", "Lists all steps that a test can use")
    steps.add_argument("--markdown", action="store_true")
    schema = add("schema", "Writes the JSON schema of a file, for the help in an editor")
    schema.add_argument("kind", choices=["tests", "project", "bench", "pipeline", "steps"])
    return parser


def main(arguments: list[str] | None = None) -> int:
    args = _parser().parse_args(arguments)
    screen = logging.StreamHandler()
    # On the handler and not on the logger, because `run.log` always gets everything
    screen.setLevel(logging.INFO if args.verbose else logging.WARNING)
    logging.basicConfig(format="%(message)s", handlers=[screen])
    logging.getLogger("can").setLevel(logging.ERROR)
    logging.getLogger("isotp").setLevel(logging.ERROR)
    try:
        return globals()[f"_{args.command}"](args)
    except SmokeError as error:
        print(f"Error: {error}", file=sys.stderr)
        return WRONG_FILES


def _pairs(items: list[str]) -> dict[str, str]:
    if wrong := [item for item in items if "=" not in item]:
        raise SmokeError(f"write NAME=VALUE, not {wrong[0]}")
    return dict(item.split("=", 1) for item in items)


def _files(args):
    from ecu_smoke.engine.plan import Planner
    from ecu_smoke.spec.files import load_bench, load_project, load_tests

    project = load_project(args.project, folders=args.tests)
    bench = load_bench(args.bench) if getattr(args, "bench", None) else None
    tests = load_tests(project)
    build = _pairs(getattr(args, "build", []))
    return project, bench, tests, build, Planner(tests, project, build)


def _load(args):
    *files, planner = _files(args)
    return *files, planner.plan(files[1], args.level, args.only)


def _print_problems(planned) -> int:
    invalid = 0
    for item in planned:
        if item.status != "ready":
            invalid += item.status == "invalid"
            print(f"{item.status:11} {item.key}: {item.reason}")
    return invalid


def _validate(args) -> int:
    from ecu_smoke.engine.release import unknown_deviations
    from ecu_smoke.spec.trace import load
    from ecu_smoke.spec.usage import hints

    project, bench, tests, _, planner = _files(args)
    planned = planner.plan(bench, args.level, args.only)
    for hint in hints(tests, project) + unknown_deviations(project, tests.tests, load(project)):
        print(f"{'hint':11} {hint}")
    own = planner.self_test(bench) if bench else None
    invalid = _print_problems([*planned, *([own] if own else [])])
    ready = sum(item.status == "ready" for item in planned)
    print(f"{ready} of {len(planned)} are ready to run, {invalid} are invalid")
    return WRONG_FILES if invalid else 0


def _e2e(args) -> int:
    from ecu_smoke.can.database import load_databases
    from ecu_smoke.can.protection import AUTOSAR, STANDARD, fitting
    from ecu_smoke.spec.files import load_project
    from ecu_smoke.spec.types import parse_bytes

    if not args.project:
        if args.message:
            raise SmokeError("a message needs --project")
        for name, profile in (AUTOSAR | STANDARD).items():
            print(f"{name:15} {profile.about}")
        return 0
    protections = {
        name: protection
        for database in load_databases(load_project(args.project)).values()
        for name, protection in database.protection.items()
    }
    if not args.message:
        for name, protection in protections.items():
            print(f"{name}: {protection}")
        return 0
    if args.message not in protections:
        raise SmokeError(f"{args.message} has no `protection`. Others: {', '.join(protections)}")
    protection = protections[args.message]
    print(f"{args.message}: {protection}")
    try:
        frames = [parse_bytes(x) for x in args.frames]
    except ValueError as error:
        raise SmokeError(str(error)) from error
    reasons = [protection.wrong(x) for x in frames]
    for frame, reason in zip(frames, reasons, strict=True):
        counter = (
            f"right, counter {protection.counter_of(frame)}" if protection.counter else "right"
        )
        print(f"  {frame.hex(' ').upper()}: {reason or counter}")
    if not any(reasons):
        return 0
    if found := fitting(protection, frames):
        print("These settings fit" + (":" if len(frames) > 2 else ". Take more frames to be sure:"))
        print("\n".join(f"  {x}" for x in found))
    return 1


def _run(args) -> int:
    from ecu_smoke.bench import Bench

    project, config, tests, build, planned = _load(args)
    if any(item.status == "invalid" for item in planned):
        _print_problems(planned)
        return WRONG_FILES
    if args.repeat < 1:
        raise SmokeError("--repeat needs a number from 1")
    if args.release and args.repeat > 1:
        raise SmokeError("--release looks at one run, so it does not go with --repeat")
    _wants_release(args, project)
    output, results, code = _output(args, project), [], 0
    for number in range(1, args.repeat + 1):
        folder = output / f"{number:03}" if args.repeat > 1 else output
        bench = Bench(config, project, folder)
        if args.defect:
            bench.break_simulation(args.defect)
        result = _finish(bench, tests, build, lambda runner: runner.run(planned))
        results.append(result)
        code = max(code, _code(args, result))
        if result.verdict == "canceled":
            break
    return _stability(results, output) if args.repeat > 1 else code


def _stability(results, output: Path) -> int:
    """A test whose verdict changes on the same software and bench cannot be trusted."""
    from ecu_smoke.report.stability import stability

    found = stability(results)
    (output / "stability.json").write_text(json.dumps(found, indent=1), encoding="utf-8")
    unstable = [test for test in found["tests"] if not test["stable"]]
    print(f"\n{found['runs']} runs: {len(found['tests']) - len(unstable)} tests are stable")
    for test in unstable:
        counts = ", ".join(f"{number} {verdict}" for verdict, number in test["verdicts"].items())
        print(f"not stable  {test['test']}: {counts}")
    good = all(
        set(test["verdicts"]) <= {"passed", "not set up", "skipped"} for test in found["tests"]
    )
    return 0 if good and not unstable else 1


def _output(args, project) -> Path:
    stamp = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    output = args.output or Path("results") / f"{project.project}_{stamp}"
    output.mkdir(parents=True, exist_ok=True)
    return output


def _finish(bench, tests, build, run):
    from ecu_smoke.engine.runner import Runner
    from ecu_smoke.report import write

    cancel = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: cancel.set())

    def show(kind, data):
        if kind in ("test_finished", "stage_finished"):
            what = f"{data['test']}  {data['title']}" if "test" in data else f"= {data['stage']}"
            reason = f"  {data['reason']}" if data["reason"] else ""
            print(f"{data['verdict']:11} {what}{reason}", flush=True)

    result = run(Runner(bench, tests, build, cancel, show, _ask if sys.stdin.isatty() else None))
    report = write(result, bench.output)
    counts = ", ".join(f"{number} {verdict}" for verdict, number in result.counts().items())
    if result.problem:
        print(f"Error: {result.problem}")
    if result.unsafe:
        print(f"NOT SAFE, look at the bench now: {result.unsafe}")
    print(f"\n{result.verdict.upper()}: {counts} in {result.duration:.1f} s")
    if result.release:
        _print_release(result.release)
    print(f"Report: {report}")
    return result


def _print_release(release) -> None:
    print(f"Release criteria: {'met' if release.met else 'NOT met'}")
    for criterion in release.criteria:
        if criterion.met:
            continue
        print(f"  {criterion.name}: {len(criterion.open)} open")
        print("\n".join(f"    {text}" for text in criterion.open[:5]))
        if len(criterion.open) > 5:
            print("    and more, see the report")


def _ask(message: str, timeout: float, cancel: threading.Event) -> tuple[bool, str]:
    return input(f"{message} [y/n] ").strip().lower().startswith("y"), getpass.getuser()


def _pipeline(args) -> int:
    from ecu_smoke.bench import Bench
    from ecu_smoke.spec.files import load
    from ecu_smoke.spec.models import Pipeline

    project, config, tests, build, planner = _files(args)
    _wants_release(args, project)
    stages = planner.plan_pipeline(load(Pipeline, args.file), _pairs(args.set), config)
    if wrong := [stage for stage in stages if stage.status == "invalid"]:
        for stage in wrong:
            print(f"invalid     {stage.stage.name}: {stage.reason}")
        return WRONG_FILES
    bench = Bench(config, project, _output(args, project))
    result = _finish(bench, tests, build, lambda runner: runner.run_pipeline(stages))
    return _code(args, result)


def _wants_release(args, project) -> None:
    if args.release and not project.release:
        raise SmokeError(f"project {project.project} has no `release`, see docs/release.md")


def _code(args, result) -> int:
    wanted = getattr(args, "release", False)
    good = result.verdict == "passed" and (not wanted or result.release.met) and not result.unsafe
    return 0 if good else 1


def _explain(args) -> int:
    from ecu_smoke.report import explain

    _, bench, *_, planner = _files(args)
    names = args.names
    print(explain.some(planner, names, bench) if names else explain.everything(planner), end="")
    return 0


def _new(args) -> int:
    from ecu_smoke.spec import starter
    from ecu_smoke.spec.files import load_tests

    folder: Path = args.folder
    if folder.exists():
        raise SmokeError(f"{folder} is already there")
    tests = load_tests([*args.tests, *args.layer])
    if args.kind == "layer":
        files = starter.layer(folder.name, tests)
    else:
        text = starter.project(folder.name, folder.resolve(), tests, len(args.tests))
        files = {"project.yaml": text}
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
        print(folder / name)
    return 0


def _spec(args) -> int:
    from ecu_smoke.report.spec import document, specification
    from ecu_smoke.spec.files import load_project, load_tests

    project = load_project(args.project, folders=args.tests) if args.project else None
    write = document if args.output and args.output.suffix == ".html" else specification
    _write(write(load_tests(project or args.tests), project), args.output)
    return 0


def _lint(args) -> int:
    from ecu_smoke.report.lint import RULES, lint
    from ecu_smoke.spec.files import load_project, load_tests

    project = load_project(args.project, folders=args.tests) if args.project else None
    tests = load_tests(project or args.tests)
    if unknown := set(args.ignore) - set(RULES):
        raise SmokeError(f"no rule {', '.join(unknown)}. There are: {', '.join(RULES)}")
    found = lint(tests, project, args.ignore)
    for finding in found:
        print(f"{finding.rule:11} {finding.test}: {finding.text}")
    wrong = len({finding.test for finding in found})
    print(f"{len(tests.tests) - wrong} of {len(tests.tests)} tests have no finding")
    return 1 if found else 0


def _trace(args) -> int:
    """1: a requirement has no test, or a test names one that is not there"""
    from ecu_smoke.report import matrix
    from ecu_smoke.spec import trace

    project, bench, *_, planner = _files(args)
    if not project.requirements:
        raise SmokeError(f"project {project.project} names no file in `requirements`")
    planned = planner.plan(bench)
    found = trace.trace(
        project,
        trace.load(project),
        {item.key: item.test.references for item in planned},
        matrix.verdicts(args.result)
        if args.result
        else {item.key: item.status for item in planned},
    )
    as_csv = args.output and args.output.suffix == ".csv"
    _write(matrix.table(found) if as_csv else matrix.markdown(found, project), args.output)
    missing = [entry.requirement.id for entry in found.state("no test")]
    for name, what in (("no test", missing), ("unknown", list(found.unknown))):
        if what:
            print(f"{name:11} {', '.join(what)}", file=sys.stderr)
    return 1 if missing or found.unknown else 0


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
    if not all(works for *_, works in found):
        return 1
    return _self_test(args) if args.self_test else 0


def _self_test(args) -> int:
    from ecu_smoke.bench import Bench

    project, config, tests, build, planner = _files(args)
    planned = planner.self_test(config)
    if not planned:
        raise SmokeError(f"bench {config.bench} has no `self_test`")
    if _print_problems([planned]):
        return WRONG_FILES
    bench = Bench(config, project, _output(args, project))
    return _code(args, _finish(bench, tests, build, lambda runner: runner.self_test(planned)))


def _scan(args) -> int:
    from ecu_smoke.scan import scan

    for kind, found in scan().items():
        print(f"{kind}:")
        print("\n".join(f"  {name}\n    {settings}" for name, settings in found) or "  nothing")
    return 0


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
    from pydantic import BaseModel

    from ecu_smoke.spec.models import BenchConfig, Pipeline, Project, TestFile
    from ecu_smoke.steps import steps

    if args.kind == "steps":
        found = {name: cls.model_json_schema() for name, cls in steps().items()}
    else:
        models: dict[str, type[BaseModel]] = {
            "tests": TestFile,
            "project": Project,
            "bench": BenchConfig,
            "pipeline": Pipeline,
        }
        model = models[args.kind]
        found = model.model_json_schema()
    print(json.dumps(found, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
