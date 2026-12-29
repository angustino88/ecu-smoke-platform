"""Base team, customer team and project team: each keeps only what is theirs."""

import json

import pytest
import yaml

from ecu_smoke.cli import main
from ecu_smoke.engine.plan import Planner
from ecu_smoke.errors import SpecError
from ecu_smoke.report.spec import document, specification
from ecu_smoke.simulation.world import DEMO
from ecu_smoke.spec import explain
from ecu_smoke.spec.adjust import adjusted
from ecu_smoke.spec.files import load_project, load_tests
from ecu_smoke.spec.links import link
from ecu_smoke.spec.usage import hints, uses

BASE = {
    "set.yaml": """
name: Platform tests
version: 1.4.0
team: Base team
before_each: [{use: ecu.start}]
""",
    "base.yaml": """
parameters:
  start_time: {type: time, about: Longest time until the first message, default: 800ms, max: 5}
  tolerance: {type: time, default: 200ms}
  limit: {type: number, unit: A, about: Highest current, min: 0}
lists:
  faults:
    about: One row for each fault
    fields:
      dtc: {type: dtc, needed: true}
      debounce: {type: time, default: 100ms}
blocks:
  ecu.start:
    description: Switch the ECU on
    steps: [{wait: "${start_time}"}]
tests:
  - {id: BASE-001, title: Starts, level: smoke, steps: [{wait: "${tolerance}"}]}
  - {id: BASE-002, title: Sleeps, steps: [{wait: "${tolerance}"}]}
  - {id: FM-001, title: A fault is found, for_each: faults, steps: [{wait: "${row.debounce}"}]}
""",
}
CUSTOMER = {
    "set.yaml": """
name: OEM A
version: 2.0.0
team: Team OEM A
needs: {platform: ">=1.2,<2"}
""",
    "defaults.yaml": """
values: {tolerance: 300ms, limit: 2}
lists:
  faults:
    - {name: LowVoltage, dtc: 0x9A0001}
adjust:
  BASE-001:
    reason: Chapter 4 of the specification of OEM A
    values: {tolerance: 50ms}
    timeout: 5min
buses: {body: {database: can/oem.dbc, network_management: [NM_Gateway]}}
uds: {functional_id: 0x7DF}
references: {BASE-001: [CB-12]}
reference_links: {"CB-*": "https://alm.example.com/cb/issue/*"}
""",
    "more.yaml": """
tests:
  - {id: OEMA-SLEEP-001, title: Sleeps as OEM A wants it, replaces: BASE-002, steps: [{wait: 1ms}]}
""",
}


class Layers:
    def __init__(self, folder):
        self.folder = folder
        self.write("platform", BASE)
        self.write("customers/oem-a", CUSTOMER)
        self.data = {"project": "bcm", "layers": ["../../customers/oem-a"]}

    def write(self, place, files):
        for name, text in files.items():
            path = self.folder / place / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def load(self, overlay=None):
        self.write("projects/bcm", {"project.yaml": yaml.safe_dump(self.data)})
        file = self.folder / "projects/bcm/project.yaml"
        project = load_project(file, overlay, [self.folder / "platform"])
        return Planner(load_tests(project), project)

    def plan(self, overlay=None, **options):
        return {p.key: p for p in self.load(overlay).plan(**options)}


@pytest.fixture
def layers(tmp_path):
    return Layers(tmp_path)


def waits(planned):
    return [step.model.time for step in planned.steps]


def test_the_layer_above_counts(layers):
    planned = layers.plan()
    assert planned["BASE-001"].setup[0].children[0].model.time == 0.8  # default of the test
    assert waits(planned["BASE-001"]) == [0.05]  # only for this test, from the customer
    project = layers.load().project
    assert project.values == {"tolerance": "300ms", "limit": 2}
    assert project.origin_of("values.tolerance") == "oem-a"

    layers.data["values"] = {"tolerance": "400ms", "limit": None}
    project = layers.load().project
    assert project.values == {"tolerance": "400ms"}  # null takes a value away
    assert project.origin_of("values.tolerance") == "project"

    project = layers.load({"values": {"tolerance": "500ms"}}).project
    assert project.values == {"tolerance": "500ms", "limit": 2}  # instead of those of the file
    assert project.origin_of("values.tolerance") == "web"


def test_rows_of_a_list_are_merged_by_their_name(layers):
    layers.data["lists"] = {
        "faults": [{"name": "LowVoltage", "debounce": "1s"}, {"name": "Lamp", "dtc": 0x9A0002}]
    }
    planner = layers.load()
    assert planner.rows("faults") == [
        {"name": "LowVoltage", "dtc": 0x9A0001, "debounce": "1s"},
        {"name": "Lamp", "dtc": 0x9A0002, "debounce": "100ms"},  # default of the field
    ]
    layers.data["lists"]["faults"][0]["leave_out"] = "This ECU has no such monitor"
    assert [row["name"] for row in layers.load().rows("faults")] == ["Lamp"]


def test_an_adjustment_names_its_reason_and_keeps_the_test(layers):
    planned = layers.plan()["BASE-001"]
    assert planned.test.timeout == 300
    assert planned.adjusted == ["oem-a: Chapter 4 of the specification of OEM A"]
    assert planned.test.references == ["CB-12"]
    assert planned.test.owner == "Base team"

    layers.data["adjust"] = {
        "BASE-*": {"reason": "This ECU has a long start", "level": "full", "owner": "Team BCM"},
        "FM-001[LowVoltage]": {"reason": "Most important fault", "level": "smoke"},
        "BASE-001": {"values": {"tolerance": "70ms"}},
    }
    assert set(layers.plan(level="smoke")) == {"FM-001[LowVoltage]"}
    planned = layers.plan()["BASE-001"]
    assert waits(planned) == [0.07]
    assert planned.test.owner == "Team BCM"
    assert len(planned.adjusted) == 2


def test_more_steps_before_and_after_a_test(layers):
    layers.data["adjust"] = {
        "BASE-001": {"setup": [{"wait": "3ms"}], "teardown": [{"wait": "4ms"}]}
    }
    planned = layers.plan()["BASE-001"]
    assert planned.setup[-1].model.time == 0.003
    assert planned.teardown[-1].model.time == 0.004


def test_a_row_can_be_switched_off(layers):
    layers.data["skip"] = {"FM-001[Low*]": "Is tested by hand on the vehicle"}
    planned = layers.plan()["FM-001[LowVoltage]"]
    assert (planned.status, planned.reason) == ("skipped", "Is tested by hand on the vehicle")


def test_a_test_replaces_another_one(layers):
    planned = layers.plan()
    assert planned["BASE-002"].reason == "replaced by OEMA-SLEEP-001 of oem-a"
    assert planned["OEMA-SLEEP-001"].status == "ready"
    assert planned["OEMA-SLEEP-001"].test.owner == "Team OEM A"
    assert planned["OEMA-SLEEP-001"].setup, "starts like the layer below"


def test_a_block_is_replaced_only_with_a_reason(layers):
    block = "blocks:\n  ecu.start:\n    {}steps: [{{wait: 5ms}}, {{use: ecu.start@platform}}]\n"
    layers.write("customers/oem-a", {"blocks.yaml": block.format("")})
    with pytest.raises(SpecError, match="give the reason in `replaces`"):
        layers.load()
    layers.write(
        "customers/oem-a", {"blocks.yaml": block.format("replaces: Ignition comes first\n    ")}
    )
    start = layers.plan()["BASE-001"].setup[0]
    assert [c.name for c in start.children] == ["wait", "group"]
    assert start.children[1].children[0].model.time == 0.8  # the one of the layer below
    layers.write("customers/oem-a", {"blocks.yaml": block.format("").replace("ecu.start:", "x.y:")})
    layers.load()
    text = block.format("replaces: There is none\n    ").replace("  ecu.start:", "  x.y:")
    layers.write("customers/oem-a", {"blocks.yaml": text})
    with pytest.raises(SpecError, match="x.y replaces nothing"):
        layers.load()


def test_versions_that_do_not_fit_are_refused(layers):
    layers.data["needs"] = {"platform": ">=1.4", "oem-a": "2.0.0", "framework": ">=0.1"}
    layers.load()
    for needs, text in (
        ({"platform": ">=1.5,<2"}, "needs platform >=1.5,<2, but here is version 1.4.0"),
        ({"oem-b": ">=1"}, "needs oem-b, but the project does not use this layer"),
        ({"platform": "newest"}, "'newest' is not a version"),
    ):
        layers.data["needs"] = needs
        with pytest.raises(SpecError, match=text):
            layers.load()
    del layers.data["needs"]
    layers.write("platform", {"set.yaml": BASE["set.yaml"].replace("1.4.0", "2.0.0")})
    with pytest.raises(SpecError, match="OEM A needs platform >=1.2,<2, but here is version 2.0.0"):
        layers.load()


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"values": {"tolerance": 200}}, "values.tolerance: 200 is not a time"),
        ({"values": {"start_time": "9s"}}, "values.start_time: 9s is more than 5 s"),
        ({"values": {"limit": "2 A"}}, "values.limit: '2 A' is not a number"),
        ({"values": {"limit": -1}}, "values.limit: -1 is less than 0 A"),
        (
            {"lists": {"faults": [{"name": "X", "dtc": 1, "debonce": "1s"}]}},
            "lists.faults, X: there is no field debonce. Did you mean debounce",
        ),
        ({"lists": {"faults": [{"name": "X"}]}}, "lists.faults, X: dtc is missing"),
        (
            {"adjust": {"BASE-001": {"values": {"tolerance": 1}}}},
            "adjust.BASE-001.values.tolerance",
        ),
        ({"adjust": {"BASE-009": {"reason": "Not there"}}}, "adjust: there is no test BASE-009"),
        ({"skip": {"XY-*": "Not there"}}, r"skip: there is no test XY-\*"),
    ],
)
def test_wrong_data_is_found_before_the_run(layers, data, text):
    layers.data |= data
    with pytest.raises(SpecError, match=text):
        layers.load()


def test_a_mistake_names_the_layer_that_has_it(layers):
    layers.write("customers/oem-a", {"defaults.yaml": "skip: {BASE-001: no}"})
    with pytest.raises(SpecError, match=r"skip.BASE-001: .* \(from layer oem-a\)"):
        layers.load()
    layers.write("customers/oem-a", {"defaults.yaml": "project: x"})
    with pytest.raises(SpecError, match="project can only be in a project"):
        layers.load()


def test_hints_find_what_looks_like_a_mistake(layers):
    assert hints(layers.load().tests, layers.load().project) == []
    layers.data |= {
        "values": {"tolerence": "1s"},
        "skip": {"FM-001[Lmp]": "Has another name"},
        "adjust": {"BASE-001": {"values": {"limit": 1}}},
    }
    planner = layers.load()
    assert hints(planner.tests, planner.project) == [
        "values.tolerence: no test uses it. Did you mean tolerance?",
        "adjust.BASE-001: the test does not use the value limit",
        "skip.FM-001[Lmp]: no row has this name",
    ]


def test_a_bus_that_is_only_prepared_does_not_count_yet(layers):
    project = layers.load().project
    assert (project.buses, project.uds) == ({}, None)
    layers.data |= {
        "buses": {"body": {"node": "BCM"}},
        "uds": {"bus": "body", "request_id": 0x7A0, "response_id": 0x7A8},
    }
    layers.write("customers/oem-a", {"can/oem.dbc": (DEMO / "demo.dbc").read_text()})
    project = layers.load().project
    assert project.buses["body"].database == "can/oem.dbc"
    assert project.uds.functional_id == 0x7DF
    layers.data["buses"] = {"body": {"protection": {}}}
    with pytest.raises(SpecError, match="buses.body.node: Field required"):
        layers.load()


def test_the_data_of_a_test_is_read_from_its_steps(layers):
    tests = layers.load().tests
    assert uses(tests, tests.tests["FM-001"]).fields == ["debounce"]
    assert uses(tests, tests.tests["FM-001"]).values == ["start_time"]  # inside of a block


def test_a_file_of_a_layer_is_found_from_the_project(layers):
    layers.write("customers/oem-a", {"diag/key.py": "def key(seed, level): return seed"})
    project = layers.load().project
    assert project.path("diag/key.py").parent.parent.name == "oem-a"
    layers.write("projects/bcm", {"diag/key.py": "def key(seed, level): return seed"})
    assert project.path("diag/key.py").parent.parent.name == "bcm"
    assert project.reviewed("diag/key.py") == project.path("diag/key.py").resolve()
    assert project.reviewed("defaults.yaml").parent.name == "oem-a"
    for outside in ("../../platform/set.yaml", "/etc/passwd", "nothing.py"):
        assert project.reviewed(outside) is None


def test_the_documents_say_what_runs_in_the_project(layers):
    planner = layers.load()
    text = specification(planner.tests, planner.project)
    assert "**Adjusted by** oem-a: Chapter 4 of the specification of OEM A" in text
    assert "[CB-12](https://alm.example.com/cb/issue/12)" in text
    assert "**Does not run:** replaced by OEMA-SLEEP-001" in text
    assert "`tolerance` = 50ms (oem-a)" in text, "the value that counts in this test"
    assert "`tolerance` = 300ms (oem-a)" in text
    page = document(planner.tests, planner.project)
    assert 'href="https://alm.example.com/cb/issue/12"' in page and "Team OEM A" in page
    alone = specification(load_tests([layers.folder / "platform"]))
    assert "`limit`" not in alone and "`tolerance`: Default: 200ms" in alone


def test_a_reference_becomes_a_link():
    links = {"CB-*": "https://alm.example.com/cb/issue/*", "SRS_*_x": "https://docs/*.html"}
    assert link("CB-4711", links) == "https://alm.example.com/cb/issue/4711"
    assert link("SRS_a b_x", links) == "https://docs/a%20b.html"
    assert link("CB-", links) == link("AUTOSAR COM: ComTimeout", links) == ""


def test_a_page_can_show_what_is_only_from_this_project(layers):
    rows = [
        {"name": "LowVoltage", "debounce": "50ms"},
        {"name": "LampOpen", "dtc": 0x9A0101},
    ]
    layers.data["lists"] = {"faults": rows}
    planner = layers.load()
    [faults] = explain.lists(planner.tests, planner.project)
    assert [row["name"] for row in faults["rows"]] == ["LowVoltage", "LampOpen"]
    assert faults["below"] == [{"name": "LowVoltage", "dtc": 0x9A0001}]
    assert faults["origins"] == {"LowVoltage": ["oem-a", "project"], "LampOpen": ["project"]}
    tolerance = next(
        v for v in explain.values(planner.tests, planner.project) if v["name"] == "tolerance"
    )
    assert (tolerance["value"], tolerance["default"]) == ("300ms", "200ms")
    assert tolerance["only"] == [{"test": "BASE-001", "value": "50ms", "from": "oem-a"}]


def test_the_reason_of_each_team_stays_visible(layers):
    why = "This ECU starts slowly"
    planned = layers.plan({"adjust": {"BASE-001": {"reason": why, "values": {"tolerance": "1s"}}}})
    assert waits(planned["BASE-001"]) == [1.0]
    assert planned["BASE-001"].test.timeout == 300, "what the customer has decided still counts"
    customer = "Chapter 4 of the specification of OEM A"
    assert planned["BASE-001"].adjusted == [f"oem-a: {customer}", f"web: {why}"]
    planner = layers.load({"adjust": {"BASE-001": {"reason": why, "level": "full"}}})
    found = explain.changes(planner.tests, planner.project)
    assert [(c["by"], c["reason"]) for c in found if c["what"] == "BASE-001"] == [
        ("oem-a", f"{customer} (values tolerance=50ms, timeout 5min)"),
        ("web", f"{why} (level full)"),
    ]


@pytest.mark.parametrize("backwards", [False, True])
def test_the_more_exact_change_counts_in_any_order(layers, backwards):
    given = {
        "FM-*": {"reason": "All faults", "values": {"tolerance": "1s"}, "timeout": "1min"},
        "FM-001": {"reason": "This test", "values": {"tolerance": "2s"}, "level": "smoke"},
        "FM-001[Low*]": {"reason": "Some rows", "values": {"tolerance": "3s"}},
        "FM-001[LowVoltage]": {"reason": "This row", "values": {"tolerance": "4s"}},
    }
    skip = {"BASE-*": "No bench", "BASE-001": "No power supply"}
    if backwards:
        given, skip = (dict(reversed(entries.items())) for entries in (given, skip))
    project = layers.load({"adjust": given, "skip": skip}).project
    test = load_tests(project).tests["FM-001"]
    found = adjusted(test, project, row="LowVoltage")
    assert (found.values, found.test.level, found.test.timeout) == (
        {"tolerance": "4s"},
        "smoke",
        60,
    )
    assert [r.partition(": ")[2] for r in found.reasons] == [
        "All faults", "This test", "Some rows", "This row",
    ]  # fmt: skip
    assert adjusted(test, project, row="Other").values == {"tolerance": "2s"}
    assert layers.plan({"skip": skip})["BASE-001"].reason == "No power supply"


def test_the_layer_above_counts_more_than_the_more_exact_change(layers):
    given = {"BASE-*": {"reason": "A slow bench", "values": {"tolerance": "1s"}}}
    planned = layers.plan({"adjust": given})["BASE-001"]
    assert waits(planned) == [1.0]
    assert planned.test.timeout == 300, "only the customer has said something about it"
    assert [reason.partition(":")[0] for reason in planned.adjusted] == ["oem-a", "web"]


def test_the_first_change_of_all_from_the_web_has_that_origin(layers):
    del layers.data["layers"]  # nobody below has adjusted a test
    given = {"adjust": {"BASE-002": {"reason": "This ECU sleeps late", "level": "smoke"}}}
    assert layers.plan(given)["BASE-002"].adjusted == ["web: This ECU sleeps late"]
    planner = layers.load(given)
    assert [c["by"] for c in explain.changes(planner.tests, planner.project)] == ["web"]


def test_the_command_line_explains_a_project(layers, capsys):
    layers.load()
    place = ["-t", str(layers.folder / "platform")]
    project = ["-p", str(layers.folder / "projects/bcm/project.yaml")]
    assert main(["explain", *place, *project]) == 0
    shown = capsys.readouterr().out
    assert "oem-a     OEM A" in shown and "Team OEM A" in shown
    assert "replace  BASE-002  oem-a  OEMA-SLEEP-001 runs instead" in shown
    assert main(["explain", *place, *project, "tolerance", "faults", "BASE-001"]) == 0
    shown = capsys.readouterr().out
    assert "default  200ms\n  oem-a    300ms" in shown
    assert "LowVoltage  oem-a" in shown and "Wait 50ms" in shown
    assert main(["explain", *place, *project, "nothing"]) == 2


def test_new_projects_and_layers_are_valid_from_the_start(layers, capsys):
    layers.load()
    place = ["-t", str(layers.folder / "platform")]
    customer = layers.folder / "customers"
    assert main(["new", "layer", str(customer / "oem-b"), *place]) == 0
    assert "needs: {platform: '>=1.4.0,<2'}" in (customer / "oem-b/set.yaml").read_text("utf-8")
    folder = layers.folder / "projects/new"
    given = ["--layer", str(customer / "oem-a"), "--layer", str(customer / "oem-b")]
    assert main(["new", "project", str(folder), *place, *given]) == 0
    text = (folder / "project.yaml").read_text("utf-8")
    assert "layers: [../../customers/oem-a, ../../customers/oem-b]" in text
    assert "platform: '>=1.4.0,<2'" in text and "Longest time until the first message" in text
    assert "# database, network_management from oem-a" in text
    assert "#   tolerance: 300ms" in text and "from oem-a. time" in text
    assert main(["validate", *place, "-p", str(folder / "project.yaml")]) == 0
    # With the # taken away, the same text is still a valid file
    lines = [x[1:] if x.startswith("#   start_time") else x for x in text.splitlines()]
    text = "\n".join(lines).replace("values: {}", "values:")
    (folder / "project.yaml").write_text(text, encoding="utf-8")
    assert main(["validate", *place, "-p", str(folder / "project.yaml")]) == 0
    assert main(["new", "project", str(folder), *place]) == 2, "never writes over something"


def test_a_result_names_the_layer_and_who_looks_first(files, tmp_path):
    (tmp_path / "suite" / "set.yaml").write_text(
        "{name: Platform tests, version: 1.0.0, team: Base team}"
    )
    files.tests("""
tests:
  - {id: A-001, title: Fails, steps: [{python.run: "x.py:f"}]}
  - id: A-002
    title: Passes
    owner: Team X
    steps: [{python.run: {function: "x.py:g", arguments: {a: 2}}}]
""")
    (tmp_path / "x.py").write_text("""
from ecu_smoke.errors import CheckFailed
def f(ctx): raise CheckFailed("the lamp is dark")
def g(ctx, a, b=1): return f"{ctx.bench.config.bench} {a + b}"
""")
    files.project_data["references"] = {"A-001": ["CB-1"]}
    files.project_data["reference_links"] = {"CB-*": "https://alm.example.com/*"}
    result = files.run(output=tmp_path / "out")
    first, second = result.tests
    assert (first.verdict, first.reason) == ("failed", "the lamp is dark")
    assert (first.layer, first.owner, second.owner) == ("suite", "Base team", "Team X")
    assert second.steps[-1].detail == "simulation 3"
    assert list(result.to_look_at()) == ["Base team"]
    assert result.layers[0]["team"] == "Base team"

    from ecu_smoke.report import write

    page = write(result, tmp_path / "out").read_text("utf-8")
    assert 'href="https://alm.example.com/1"' in page and "Base team" in page
    data = json.loads((tmp_path / "out/result.json").read_text("utf-8"))
    assert data["tests"][0]["layer"] == "suite"


@pytest.mark.parametrize(
    ("step", "text"),
    [
        ("x.py:nothing", "x.py has no function nothing"),
        ("y.py:f", "There is no file 'y.py'"),
        ("../x.py:g", "There is no file '../x.py'"),
        ("{function: 'x.py:g'}", "x.py:g needs a"),
        ("{function: 'x.py:g', arguments: {a: 1, c: 2}}", "x.py:g has no argument c"),
    ],
)
def test_a_python_function_is_checked_without_running_it(files, tmp_path, step, text):
    code = "raise SystemExit('the server must never run this')\ndef g(ctx, a, *, b=1): pass\n"
    (tmp_path / "x.py").write_text(code)
    (tmp_path.parent / "x.py").write_text(code)
    files.tests(f"tests:\n- {{id: A-001, title: Calls, steps: [{{python.run: {step}}}]}}")
    (planned,) = files.plan()
    assert planned.status == "invalid" and text in planned.reason


def _with_values(layers, values, steps):
    each = {"of": "${row.values}", "title": "t = ${item.t}", "steps": steps}
    test = {
        "id": "SIG-001",
        "title": "Each value",
        "for_each": "signals",
        "steps": [{"each": each}],
    }
    lists = {"signals": {"fields": {"values": {"type": "rows"}}}}
    layers.write("platform", {"each.yaml": yaml.safe_dump({"lists": lists, "tests": [test]})})
    layers.data["lists"] = {"signals": [{"name": "A", **values}]}
    return layers.plan()["SIG-001[A]"]


def test_steps_run_for_each_entry_of_a_list(layers):
    planned = _with_values(
        layers, {"values": [{"t": "1ms"}, {"t": "2ms"}]}, [{"wait": "${item.t}"}]
    )
    assert planned.status == "ready"
    parts = planned.steps[0].children
    assert [part.text[0] for part in parts] == ["t = 1ms", "t = 2ms"]
    assert [part.children[0].model.time for part in parts] == [0.001, 0.002]
    planner = layers.load()
    assert uses(planner.tests, planner.tests.tests["SIG-001"], before=False).values == []
    text = specification(planner.tests, planner.project)
    assert "For each entry of `row.values`" in text and "Wait `item.t`" in text


@pytest.mark.parametrize(
    ("values", "status", "reason"),
    [
        ({}, "not set up", "signals.values is missing"),
        ({"values": []}, "invalid", "at least 1 item"),
        ({"values": [{"t": "1ms"}, {"t": "soon"}]}, "invalid", "each[2]"),
        ({"values": [{"t": "1ms"}, {"x": 1}]}, "not set up", "item.t is missing"),
    ],
)
def test_a_wrong_entry_is_found_before_the_run(layers, values, status, reason):
    planned = _with_values(layers, values, [{"wait": "${item.t}"}])
    assert (planned.status, reason in planned.reason) == (status, True), planned.reason
