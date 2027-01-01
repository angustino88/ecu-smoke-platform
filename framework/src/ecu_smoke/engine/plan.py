"""Decides before the run what can run: fills in the project data and checks every step."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from ecu_smoke.can.database import Database, load_databases
from ecu_smoke.errors import NotSetUp, SpecError
from ecu_smoke.spec.adjust import adjusted
from ecu_smoke.spec.files import TestSet, problems
from ecu_smoke.spec.models import BenchConfig, ListSource, Pipeline, Project, Stage, TestCase
from ecu_smoke.spec.variables import has_saved, resolve
from ecu_smoke.steps import Step, steps

type Status = Literal["ready", "not set up", "skipped", "invalid"]
MAX_DEPTH = 10


@dataclass
class PlannedStep:
    name: str
    args: dict[str, Any]
    model: Step | None = None  # None: `${saved...}` is only known in the run
    children: list[PlannedStep] = field(default_factory=list)
    times: int = 1
    tests: list[PlannedTest] = field(default_factory=list)  # of `suite.run`

    @property
    def text(self) -> tuple[str, str]:
        return steps()[self.name].text(self.args)


@dataclass
class PlannedTest:
    test: TestCase
    row: str = ""
    status: Status = "ready"
    reason: str = ""
    setup: list[PlannedStep] = field(default_factory=list)
    steps: list[PlannedStep] = field(default_factory=list)
    teardown: list[PlannedStep] = field(default_factory=list)
    needs: set[str] = field(default_factory=set)
    layer: str = ""
    adjusted: list[str] = field(default_factory=list)  # reasons, with the layer that has decided

    @property
    def key(self) -> str:
        return f"{self.test.id}[{self.row}]" if self.row else self.test.id


def split_step(raw: Any) -> tuple[str, dict[str, Any]]:
    """Name and fields of `- name: {...}`, `- name: value` or `- name`"""
    if isinstance(raw, str):
        raw = {raw: None}
    if not isinstance(raw, dict) or len(raw) != 1:
        raise SpecError(f"a step has one name and its fields: `- wait: 1s`, but found {raw}")
    name, args = next(iter(raw.items()))
    if name == "use":
        return name, args if isinstance(args, dict) else {"block": args}
    cls = steps().get(name)
    if not cls:
        from difflib import get_close_matches

        near = get_close_matches(str(name), steps(), 1)
        raise SpecError(f"there is no step {name}" + (f". Did you mean {near[0]}?" if near else ""))
    if args is None:
        return name, {}
    if isinstance(args, dict):
        return name, args
    if not cls.short:
        raise SpecError(f"{name} needs fields: `{name}: {{{next(iter(cls.model_fields))}: ...}}`")
    return name, {cls.short: args}


def _chosen(model: Any) -> tuple[Any, list[str]]:
    return model.level, model.only


def _names(test: TestCase) -> set[str]:
    return {test.id, test.component} | {f"tag:{tag}" for tag in test.tags}


def capabilities(bench: BenchConfig) -> set[str]:
    """What a bench has, in the words of `Step.needs`"""
    from ecu_smoke.drivers.base import drivers

    found = {f"bus:{name}" for name in bench.buses} | {f"rail:{name}" for name in bench.rails}
    if bench.rails:
        found.add("power")
    for name, settings in bench.devices.items():
        cls = drivers().get(settings.get("driver", ""))
        kind = cls.kind if cls else ""
        found |= {f"line:{line}" for line in settings.get("lines", {})}
        if kind == "debugger":
            found.add("debugger")
        elif kind == "remote":
            found.add(f"remote:{name}")
    return found


def _cannot(missing: set[str], planned: Iterable[PlannedStep], bench: BenchConfig) -> str:
    """Why the bench is not enough. Empty: it is"""
    if missing:
        return f"the bench has no {', '.join(sorted(missing))}"
    for step in planned:
        reason = step.model.missing(bench) if step.model else ""
        if reason := reason or _cannot(set(), step.children, bench):
            return reason
    return ""


@dataclass
class PlannedStage:
    stage: Stage
    status: Status = "ready"
    reason: str = ""
    steps: list[PlannedStep] = field(default_factory=list)
    needs: set[str] = field(default_factory=set)


class Planner:
    def __init__(
        self,
        tests: TestSet,
        project: Project,
        build: dict[str, Any] | None = None,
        databases: dict[str, Database] | None = None,  # already loaded, large files take long
    ):
        self.tests = tests
        self.project = project
        self._in_pipeline = False
        self.databases = load_databases(project) if databases is None else databases
        defaults = {k: p.default for k, p in tests.parameters.items() if p.default is not None}
        self._scope = defaults | project.values | {"build": project.build | (build or {})}

    def rows(self, name: str) -> list[dict[str, Any]]:
        fields = self.tests.lists[name].fields if name in self.tests.lists else {}
        defaults = {k: p.default for k, p in fields.items() if p.default is not None}
        return [defaults | row for row in self._rows(name)]

    def _rows(self, name: str) -> list[dict[str, Any]]:
        source = self.project.lists.get(name)
        if isinstance(source, ListSource):
            source = self._from_database(source)
        if not source:
            raise NotSetUp(
                f"the project has no list `{name}`" if source is None else f"{name}: empty"
            )
        return source

    def _from_database(self, source: ListSource) -> list[dict[str, Any]]:
        if source.from_bus not in self.databases:
            raise SpecError(f"the project has no bus {source.from_bus}")
        database = self.databases[source.from_bus]
        messages = database.sent if source.direction == "sent" else database.received
        return [
            {
                "name": m.name,
                "message": m.name,
                "bus": source.from_bus,
                "cycle": f"{m.cycle_time}ms",
            }
            for m in messages
            if m.cycle_time
            and m.name not in source.leave_out
            and (not source.protected or m.name in database.protection)
        ]

    # ---- Tests

    def plan(
        self,
        bench: BenchConfig | None = None,
        level: Literal["smoke", "full"] = "full",
        only: Iterable[str] = (),
    ) -> list[PlannedTest]:
        """`only`: components, test IDs, or `tag:name`"""
        wanted, result = set(only), []
        known = {name for test in self.tests.tests.values() for name in _names(test)}
        unknown = wanted - known
        if unknown:
            raise SpecError(f"there is no test, component or tag {', '.join(sorted(unknown))}")
        gates = self.tests.gates
        ordered = sorted(self.tests.tests.values(), key=lambda t: t.component not in gates)
        for test in ordered:
            if wanted and not _names(test) & wanted:
                continue
            if (
                self.project.components is not None
                and test.component not in self.project.components
            ):
                if test.component in {c for i in self.tests.info for c in i.components}:
                    continue
            result += self._test(test, level)
        if bench:
            has = capabilities(bench)
            for planned in result:
                parts = [*planned.setup, *planned.steps, *planned.teardown]
                reason = _cannot(planned.needs - has, parts, bench)
                if planned.status == "ready" and reason:
                    planned.status, planned.reason = "not set up", reason
        return result

    def self_test(self, bench: BenchConfig) -> PlannedTest | None:
        """The own steps of the bench, as a test"""
        if not bench.self_test:
            return None
        test = {"id": "BENCH-001", "title": f"The bench {bench.bench} works", "precondition": ""}
        planned = PlannedTest(TestCase.model_validate(test | {"steps": bench.self_test}))
        self._fill(planned, self._scope | {"row": {}})
        reason = _cannot(planned.needs - capabilities(bench), planned.steps, bench)
        if planned.status != "invalid" and (reason or planned.status != "ready"):
            # The bench file is wrong: a bench cannot lack what its own test needs.
            planned.status, planned.reason = "invalid", reason or planned.reason
        return planned

    def _test(self, test: TestCase, level: str) -> list[PlannedTest]:
        rows: list[dict[str, Any]] = [{}]
        whole, _ = self._changed(test)
        if test.for_each and whole.status == "ready":
            try:
                rows = self.rows(test.for_each)
            except NotSetUp as error:
                whole.status, whole.reason = "not set up", str(error)
            except SpecError as error:
                whole.status, whole.reason = "invalid", str(error)
        if whole.status != "ready":
            in_smoke = whole.test.level == "smoke" or test.smoke_if
            return [whole] if level == "full" or in_smoke else []
        result = []
        for number, row in enumerate(rows, 1):
            planned, values = self._changed(test, str(row.get("name", number)) if row else "")
            in_smoke = planned.test.level == "smoke" or row.get(str(test.smoke_if))
            if level == "smoke" and not in_smoke:
                continue
            if planned.status == "ready":
                self._fill(planned, self._scope | values | {"row": row})
            result.append(planned)
        return result

    def _changed(self, test: TestCase, row: str = "") -> tuple[PlannedTest, dict[str, Any]]:
        """With what the customer and the project have decided about it, and its own values"""
        found = adjusted(test, self.project, self.tests.team(test.id), row)
        planned = PlannedTest(found.test, row, adjusted=found.reasons)
        planned.layer = self.tests.layer.get(test.id, "")
        if new := self.tests.replaced.get(test.id):
            found.skip = f"replaced by {new} of {self.tests.layer[new]}"
        if found.skip:
            planned.status, planned.reason = "skipped", found.skip
        return planned, found.values

    def _fill(self, planned: PlannedTest, scope: dict[str, Any]) -> None:
        test, needs = planned.test, planned.needs
        try:
            first = self._steps(self.tests.before.get(test.id, []), scope, needs, "before")
            planned.setup = first + self._steps(test.setup, scope, needs, "setup")
            planned.steps = self._steps(test.steps, scope, needs, "steps")
            planned.teardown = self._steps(test.teardown, scope, needs, "teardown")
        except NotSetUp as error:
            reason = str(error).replace("row.", f"{test.for_each}.", 1)
            planned.status, planned.reason = "not set up", reason
        except SpecError as error:
            planned.status, planned.reason = "invalid", str(error)

    # ---- Pipelines

    def plan_pipeline(
        self,
        pipeline: Pipeline,
        variables: dict[str, Any] | None = None,
        bench: BenchConfig | None = None,
    ) -> list[PlannedStage]:
        given = variables or {}
        if unknown := set(given) - set(pipeline.variables):
            raise SpecError(f"the pipeline has no variable {', '.join(sorted(unknown))}")
        scope = self._scope | {"row": {}, "var": pipeline.variables | given}
        result = []
        for stage in pipeline.stages:
            planned = PlannedStage(stage)
            result.append(planned)
            try:
                self._in_pipeline = True
                planned.steps = self._steps(stage.steps, scope, planned.needs, "steps")
                for step in planned.steps:
                    if step.name == "suite.run":
                        step.tests = self.plan(bench, *_chosen(step.model))
                        wrong = [t for t in step.tests if t.status == "invalid"]
                        if wrong:
                            raise SpecError(f"{wrong[0].key}: {wrong[0].reason}")
            except NotSetUp as error:
                planned.status, planned.reason = "not set up", str(error)
            except SpecError as error:
                planned.status, planned.reason = "invalid", str(error)
            finally:
                self._in_pipeline = False
            if bench and planned.status == "ready":
                reason = _cannot(planned.needs - capabilities(bench), planned.steps, bench)
                if reason:
                    planned.status, planned.reason = "not set up", reason
        return result

    # ---- Steps

    def _steps(
        self, raw_steps: Any, scope: dict[str, Any], needs: set[str], place: str, depth: int = 0
    ) -> list[PlannedStep]:
        if not isinstance(raw_steps, list):
            raise SpecError(f"{place}: expected a list of steps")
        if depth > MAX_DEPTH:
            raise SpecError(f"{place}: blocks use each other in a circle")
        result = []
        for number, raw in enumerate(raw_steps, 1):
            here = f"{place}[{number}]"
            try:
                result.append(self._step(raw, scope, needs, here, depth))
            except NotSetUp:
                raise
            except SpecError as error:
                text = str(error)
                raise SpecError(text if text.startswith(place) else f"{here}: {text}") from error
        return result

    def _step(self, raw, scope, needs, here: str, depth: int) -> PlannedStep:
        name, args = split_step(raw)
        if name == "use":
            return self._block(args, scope, needs, here, depth)
        if name == "each":
            return self._each(args, scope, needs, here, depth)
        if name in ("group", "repeat"):
            outer = resolve({k: v for k, v in args.items() if k != "steps"}, scope)
            inner = args.get("steps")
            if isinstance(inner, str):  # `steps: ${row.inject}`
                inner = resolve(inner, scope)
            model = validate(name, outer | {"steps": inner})
            if name == "repeat":
                outer["times"] = getattr(model, "times")  # noqa: B009
            return PlannedStep(
                name,
                outer,
                model,
                self._steps(inner, scope, needs, f"{here}.{name}", depth + 1),
                getattr(model, "times", 1),
            )
        if name == "suite.run" and (depth or not self._in_pipeline):
            raise SpecError("suite.run belongs directly into a stage of a pipeline")
        args = resolve(args, scope)
        if has_saved(args):
            unknown = set(args) - set(steps()[name].model_fields)
            if unknown:
                raise SpecError(f"{name}: unknown field {', '.join(sorted(unknown))}")
            return PlannedStep(name, args)
        model = validate(name, args)
        needs |= model.needs(self.project)
        model.check(self.project, self.databases)
        return PlannedStep(name, args, model)

    def _each(self, args, scope, needs, here: str, depth: int) -> PlannedStep:
        """Every entry is planned now, so a wrong one is found before the run."""
        inner = args.get("steps")
        given = {"of": resolve(args.get("of"), scope), "steps": inner}
        validate("each", args | given)
        parts = []
        for number, item in enumerate(given["of"], 1):
            mine = scope | {"item": item}
            title = resolve(args.get("title") or str(item.get("name", number)), mine)
            children = self._steps(inner, mine, needs, f"{here}.each[{number}]", depth + 1)
            parts.append(PlannedStep("group", {"title": title}, None, children))
        return PlannedStep("group", {"title": steps()["each"].text(given)[0]}, None, parts)

    def _block(self, args, scope, needs, here: str, depth: int) -> PlannedStep:
        block_name = args.get("block")
        block = self.tests.blocks.get(block_name)
        if not block:
            raise SpecError(f"there is no block {block_name}")
        given = {k: v for k, v in args.items() if k != "block"}
        if unknown := set(given) - set(block.inputs):
            raise SpecError(f"block {block_name} has no input {', '.join(sorted(unknown))}")
        inputs = block.inputs | resolve(given, scope)
        if missing := [k for k, v in inputs.items() if v is None]:
            raise SpecError(f"block {block_name} needs {', '.join(missing)}")
        inner = scope | {"input": resolve(inputs, scope)}
        children = self._steps(block.steps, inner, needs, f"{here}.{block_name}", depth + 1)
        title = resolve(block.description or block_name, inner)
        return PlannedStep("group", {"title": title}, None, children)


def validate(name: str, args: dict[str, Any]) -> Step:
    try:
        return steps()[name].model_validate(args)
    except ValidationError as error:
        raise SpecError(f"{name}: {problems(error)}") from error
