# Base team, customer teams and project teams

Many projects share the same tests, but no two ECUs are the same. So each team keeps only what is theirs, in a layer of
its own. The layer above counts.

```
project    projects/my-ecu        values of this ECU, own tests          project team
   ▲
customer   customers/oem-a        what OEM A wants for all its ECUs      customer team
   ▲
platform   platform               tests that all projects share          base team
```

| Team | Keeps | Does not have to |
|---|---|---|
| Base team | Tests, blocks, and what they need: name, type, unit, limits, default | Know the projects |
| Customer team | Values, lists, CAN database and tests that all ECUs of this customer share | Copy a platform test |
| Project team | What is special for this ECU | Repeat what a layer below already says |

A project can stand directly on the platform tests, or on several layers: `layers: [../../customers/oem-a, ../../variants/high]`.
A later one in the list counts more.

## Start

```
ecu-smoke new layer customers/oem-b -t platform
ecu-smoke new project projects/my-ecu -t platform --layer customers/oem-b
```

The new files name everything that the tests ask for, with its meaning and its default. Take the `#` away where your ECU
has it. A test without its data is "not set up", so you can start small.

## The folder of a layer

| File | Content |
|---|---|
| `set.yaml` | Name, version, team, and which versions of other layers it needs |
| `defaults.yaml` | The same as a project file: `values`, `lists`, `buses`, `uds`, `adjust`, `skip`, `writable`, … Only the names of the project are not possible |
| Every other `*.yaml` | Tests, blocks, and what they need |

```yaml
# customers/oem-b/set.yaml
name: Customer tests OEM B
version: 1.0.0
team: Customer team OEM B
needs: {platform: ">=1.2,<2", framework: ">=0.3"}
```

Files that a layer names, such as a CAN database or a Python file, are in its own folder. If the project has a file with
the same name, that one is used.

## What tests need

The test files say it, next to the tests:

```yaml
parameters:
  start_time: {type: time, about: Longest time from power on until this message, max: 5}
  current_max: {type: number, unit: A, min: 0, about: Highest current while the ECU runs}
lists:
  identifiers:
    about: Identifiers that can be read
    fields:
      did: {type: did, needed: true, about: Identifier}
      length: {type: count, needed: true, about: Bytes}
```

With this, a wrong value is found before the run, `ecu-smoke new` knows what to ask for, and the web page shows the right
field. Give a `default` only if it is right for most ECUs. Else leave it out: then the test is "not set up" and nobody
believes a limit that no engineer has chosen.

Types: `number`, `count`, `time`, `text`, `flag`, `bytes`, `did`, `dtc`, `dtcs`, `message`, `signal`, `variable`, `rail`,
`line`, `steps`, `group`, `rows`, and `any`.

## How layers go together

| Content | What happens |
|---|---|
| Values, buses and everything with names | One by one. The layer above changes only what it names |
| Rows of a list, if each has a `name` | A new name is a new row. A known name changes only the fields that it gives |
| Other lists | The layer above replaces the whole list |
| `null` | Takes away what a layer below has given |
| `{name: VIN, leave_out: This ECU gets no VIN}` | Takes one row away, with the reason |

```yaml
# customers/oem-a/defaults.yaml                  # projects/my-ecu/project.yaml
lists:                                           lists:
  identifiers:                                     identifiers:
    - {name: VIN, did: 0xF190, length: 17}           - {name: Part number, length: 10}
    - {name: Part number, did: 0xF187, length: 11}   - {name: Coding, did: 0x0110, length: 2}
```

The project then has three rows: `VIN` as it was, `Part number` with 10 bytes, and `Coding`.

## A shared test does not fit

Do not copy it. A copy does not get the next improvement, and nobody sees that it is different.

| What you need | How |
|---|---|
| Another limit, time, level or owner in one test | `adjust` |
| More steps before or after it | `adjust` with `setup` or `teardown` |
| A test that works differently | An own test with `replaces: COM-009` |
| Another way to start the ECU | An own block `ecu.start` with `replaces: <reason>`. The old one is still there as `ecu.start@platform` |
| Not this test | `skip` |

```yaml
adjust:
  BASE-005:
    reason: OEM A wants five starts in a row before each delivery
    level: smoke
    values: {power_cycles: 5}         # only in this test
  "FM-002[LeftLampOpen]":             # only for this row
    reason: The lamp driver needs longer to see an open load
    values: {tolerance: 500ms}
skip:
  DIAG-010: The routines of this ECU come with the next release
```

`COM-*` means all tests of COM. If several entries say something about the same test, the layer above counts, and in one
layer the entry that names the test more exactly: `FM-002[LeftLampOpen]` before `FM-002` before `FM-*`. Their order in the
file does not matter.

`adjust`, `skip` and a block that replaces another one need a reason. A test that replaces another one says it in its own
`objective`. The report, the test specification and the web page show each change with the layer that has decided it. When
two teams change the same test, both reasons stay visible.

## Who has said that?

```
ecu-smoke explain -t platform -p projects/my-ecu/project.yaml                      # everything
ecu-smoke explain -t platform -p projects/my-ecu/project.yaml start_time BASE-005  # a value and a test
```

It shows the layers, where each value and row comes from, which tests use it, and what is changed and why. A test is
shown with all its steps, as it really runs. The page **Project data** shows the same.

`validate` also gives a hint for what has no effect, such as a value that no test uses.

## Versions

Raise `version` in `set.yaml` with each change that others notice:

| Change | Version |
|---|---|
| A text, or a correction that no project notices | 1.2.0 → 1.2.1 |
| A new test, or a new value with a default | 1.2.0 → 1.3.0 |
| A value with another name or meaning, or a test that is gone | 1.2.0 → 2.0.0 |

`needs` in a layer and in a project says which versions fit. A project can write `platform_tests: ">=1.2,<2"` for the
platform tests. With a wrong version, nothing runs, and the message names both sides. Each report has the version of
every layer.

Let the CI run `ecu-smoke validate` for every project. Then the base team sees before a merge which project a change
breaks.

## Requirements

They stay in codebeamer, DOORS or your documents. A test only names their IDs, and the pages make links of them. With an
export as CSV, also those without a test are visible: [release.md](release.md).

```yaml
references:
  BASE-001: [CB-1201]                 # for a test of a layer below
reference_links:
  CB-*: https://codebeamer.example.com/cb/issue/*
```

An own test has its `references` in the test itself.

## What the server allows

On the web page, people can change values, lists, `adjust`, `skip` and `references` of a project. What they save counts
instead of the same part of `project.yaml`. The layers below still count.

Everything that can damage hardware or start a program stays in Git, where a second person reviews it: layers, buses,
`writable`, `commands`, `flash`, Python files and the bench files.
