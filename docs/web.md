# The web page

| Page | What you do there |
|---|---|
| **Overview** | See the newest result, and if the software gets better or worse: pass rate, each run, which component fails in which run, tests that fail most, unstable and slow tests, causes of failures, and what the benches have done |
| **Runs** | Find a run, start one, watch it step by step, cancel it, answer its questions |
| **History** | Results of each test over the last runs, as a table of tests and runs |
| **Requirements** | Which test checks which requirement, and its newest result. **Without any test** shows the gaps, if the project has a file with its requirements. The ID leads to codebeamer, DOORS or your document |
| **Tests** | Look at all tests in words. Write own tests, check them, try them on a bench. Change a shared test for this project. See the history and the measured values of a test |
| **Project data** | See the layers of the project, and fill in what the tests need: variables, limits, DTCs. Change a shared test or switch it off, with a reason |
| **Pipelines** | Say what happens in which order, and when it starts by itself |
| **Builds** | Upload the ELF, HEX, BIN or IMG files of a software version |
| **Benches** | See who is free, what each bench has done in the last hours or days, what waits and why, and how a bench is connected. Check devices, book or block a bench, set up an agent |
| **Settings** | Administrators: load the tests from Git, give roles, read the log |

The address of a page has everything that you have chosen: filters, tab, test. So copy it to show somebody the same.

| Key | |
|---|---|
| `Ctrl K` or `/` | Search pages, tests, pipelines, builds and runs. A number opens the run |
| `F`, `J`, `K` | In a run: next failure, next test, test before |
| `R` | Review the failure |
| `M` | Make the menu narrow or wide |
| `?` | All keys |
| `Ctrl S` | Save a test, a pipeline or the project data |

The menu of your name has the theme (light, dark, or as the computer), all keys, and sign-out. **Settings** is the wheel beside it.

The benches are always in view at the bottom of the menu: a ring fills up while a run goes on. A red mark with a
number means that so many runs have failed one after the other, so look at the bench itself too. Point at a bench to see its
last runs. A click opens its run, or its card on the page **Benches**. With more than six
benches, those that work or are blocked come first.

## Read the pictures

| Picture | Where | What it says |
|---|---|---|
| Row of small columns | Overview, Benches, Pipelines, history of a test | The last results, newest at the right. A failure is red and also taller |
| Field of squares | Run, below each stage | One square for each test. A failure has a white dot, an empty square still waits or was not run |
| Components and runs | Overview | How many tests have failed. A red column is a bad build, a red row is a weak component |
| Rows with blocks | Overview, Benches | When each bench has worked. The number at the right is its share of the time |
| PC, wires, ECU | Benches | What the bench can do. Green is ready, moving blue works, dashed gray is offline |
| **Time** | Run | When each test has run and how long, or the slowest first |

Point at a mark to see more, click to open it. With the keyboard, `Tab` goes to the picture, `←` `→` choose and `Enter` opens.
The time that is left of a run is a guess from the last five runs of its pipeline.

## First run

1. **Builds → Upload a build.** Type the version as the ECU reports it, and choose the files.
2. **Project data.** **Missing** shows what the tests still need. A test without its data is *Not set up* and is not run.
3. **Pipelines → New pipeline.** It already has a stage with the smoke tests and one with all tests. Add a stage
   before them with the step `flash.run`. **Check** finds mistakes, **Save** keeps it.
4. **Run.** Choose the build and the bench.

## A run has failed

1. The page of the run opens at the first failure. **Compared with** says what is new: *New failure*, *Still failing*
   or *Fixed*. Choose another run to compare with.
2. Read the reason. **Steps** has each step with its measured values, limits and curves. **Bench at the failure** has the supply
   and the last messages on the bus. **History** says if the test has failed before.
3. **Review** says why it has failed. The result does not change, but your team knows what is open:

| Cause | For |
|---|---|
| Software of the ECU | A real defect of the build. Add the ticket |
| Test or its data | The test is wrong, or the project data is |
| Bench | Wiring, supply, tools or the network |
| No problem | Known and accepted |

One review can cover several tests with the same cause. When a test fails again with the same reason, the page shows the
review of the last time, and you can use it again.

4. **Run again → Only the failed tests** says if the failure comes back.

**Measured values** has all numbers of the run next to those of the run before. A value close to its limit is a warning,
although the test has passed. **CSV** opens them in Excel. **Files** has the report, `junit.xml`, the log and the bus logs
(BLF, for CANoe or CANalyzer).

If the project has release criteria, the run also says which of them are met. They help a person to decide and release nothing
by themselves, see [release.md](release.md).

## Pipelines

A pipeline has stages, and a stage has steps. A stage runs after success, only after a failure, or always, for
example to switch the power off.

| Step | For |
|---|---|
| `flash.run` | Flash the build with a profile of the project: TRACE32, a program, or a remote computer |
| `suite.run` | Run the smoke or all tests. `only` takes components, IDs or tags: `COM, DIAG-003, tag:lamp` |
| `user.confirm` | Ask a person: *Is the harness connected?* Every page shows the question. **No** stops the stage |
| `cmd.run` | A program that the project file allows |
| All others | Power, CAN, UDS, variables, relays. See [steps.md](steps.md) |

`${build.sw_version}`, `${build.elf}` and `${build.hex}` are the build. **Variables** of the pipeline are
`${var.name}`, and the person who starts the run can change them.

## Own tests

**New test**, or **Copy as a new test** from a platform test. The ID starts with the component:
`COM-LAMP-001`. The form offers the messages and signals of the CAN database, and the variables of the newest
ELF file. Move steps with the mouse or the arrows. The tab **YAML** shows the same test as text.

**Try on a bench** runs the test as it is on the page, before you save it. This does not count for the history.
**Versions** shows who has changed what, line by line, and loads an old version.

## Project data

The top of the page shows the layers of the project: the platform tests, often those of a customer, and this project. The
layer at the right counts. [layers.md](layers.md) has the rules.

- **Gray text in a field** is the value of the layer below. Leave it if it is right, or type your own. The arrow beside the
  field goes back to the value below.
- **From** says who has given a value. Below your own one stands what it is in place of.
- A wrong value is marked at once, with its limits. A value that you have to choose yourself has no default on purpose.
- **Lists** has the rows of all layers in one table. Your own cells are blue. The sign at the end of a row takes a row of
  another layer out, with a reason, or deletes your own row.

### A shared test does not fit

**Tests → the test → Change for this project**, or **Project data → Changes to shared tests**. Give another limit for only
this test, another level or time, more steps before or after it, or switch it off. Say why: the report shows it. The test
stays shared, so you still get each improvement.

## Who has to look

Each test has an owner: a person, or else the team of its layer. **Overview → Who has to look** counts the
failures of each team in the chosen time, and how many nobody has reviewed. Its link opens the newest run with such a
failure. In a run, **Owner** shows only the tests of one team.

## Fault codes from Excel

In **Project data → Lists**, list `faults`: copy the cells in Excel, choose the first cell in the table and paste. Press the
cell in the column `inject` to say how the fault is made, and `remove` to say how it goes away.
