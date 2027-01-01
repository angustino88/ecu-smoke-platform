# From a test to a release

A run is `passed` if nothing has failed. This is not enough to release a build: tests can be missing because nobody has
filled in their data, and a requirement can have no test at all. This page is about what closes the gap.

## What a test case says about itself

```yaml
- id: COM-005
  title: A missing message is detected after its timeout, and the substitute value is used
  objective: The software must not go on with an old value.
  methods: [fault-injection]
  design: [requirements-analysis]
  status: draft
  references: [SWR-014]
```

| Field | Values |
|---|---|
| `methods`, what kind of test it is | `requirements`, `interface`, `fault-injection`, `resource-usage` |
| `design`, how its values and steps were found | `requirements-analysis`, `equivalence-classes`, `boundary-values`, `error-guessing`, `functional-dependencies`, `operational-use-cases` |
| `status` | `draft`, or `approved` after a second person has reviewed it. The review itself is the pull request in Git |

The words come from ISO 26262-6. Which of them your ASIL needs is a decision of your project, and your safety manager has
the tables of the standard. This tool only shows what you have said.

`ecu-smoke lint -t platform` looks at the test cases as a reviewer would: does a test check anything, does it say why it
exists, does it have a method and a reference? `--ignore references` leaves a rule out.

## Requirements

They stay in codebeamer, DOORS or Excel. The project names an export as CSV, with comma, semicolon or tab:

```yaml
requirements:
  software:
    file: requirements/software.csv
    ids: SWR-*                          # a reference that looks like this must be in the file
    columns: {id: ID, title: Summary, asil: ASIL}
    only: {Verified by: [Smoke test]}   # the other rows do not count
references:
  BASE-001: [SWR-001]                   # for a test of a layer below
  "FM-007[LockMotor]": [SWR-022]        # for one row of it
```

A layer can have its own file, such as that of a customer. An ASIL is `QM`, `A` to `D`, or `B(D)` after a decomposition.
A test gets the highest ASIL of its requirements.

```
ecu-smoke trace -t platform -p project.yaml                          # before a run: is there a test for each of them?
ecu-smoke trace -t platform -p project.yaml -r result.json -o trace.csv      # after it: has each one passed?
```

It ends with 1 if a requirement has no test, or if a test names one that is not in the file.

| State | Meaning |
|---|---|
| passed | At least one test has passed, and none is open |
| failed | One of its tests has failed or had an error |
| open | A test has no result, or all of its tests are switched off |
| no test | No test names it |

## Release criteria

```yaml
release:
  level: full             # every test of this level needs a result
  requirements: true      # every requirement has passed
  approved: true          # every test that counts is approved
  calibrated: true        # the equipment of the bench is calibrated
  simulation: false       # a run on the simulated ECU is not enough
  deviations:
    "FM-008[LeftLampOpen]":
      reason: The monitor gets its condition with the next release
      approved_by: Name of the person
      until: 2027-03-31
```

`ecu-smoke run … --release` ends with 1 if one of them is open, so a pipeline of Jenkins or GitHub can stop there. Without
`--release`, the report and the page of the run show them all the same.

- The criteria never change a verdict. A failed test stays failed, also with a deviation.
- A test in `skip` does not count, because it has a reason there. A test that is "not set up" does.
- A deviation is about one test, one row or one requirement. If a test stays open, its requirement is open too and needs
  a deviation of its own: somebody has to decide about both.
- After `until`, it does not count any more. One that fits nothing is an error before the run.
- A test that was written on the web page never counts as approved, because nobody has reviewed it in Git.
- `release` itself stays in Git. The web page shows it but cannot change it.

**A person still releases the build.** The criteria say what this person has to look at.

## What the report keeps

Tests and their version, the Git commit of the test files, the build, the versions of the layers, the bench with its
devices, and its `equipment` with serial number and calibration:

```yaml
# bench file
equipment:
  dp832: {about: Rigol DP832 power supply, serial: DP8C…, certificate: CAL-0001, calibrated_until: 2027-06-30}
```

`result.json` has all of it as data, and `junit.xml` has method, ASIL and status of each test for other tools.
