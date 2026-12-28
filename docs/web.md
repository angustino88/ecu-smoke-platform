# The web page

| Page | What you do there |
|---|---|
| **Runs** | Start a run, watch it step by step, cancel it, answer its questions, open the report and the bus log |
| **Pipelines** | Say what happens in which order, and when it starts by itself |
| **Tests** | Look at all tests in words. Write own tests, check them, try them on a bench |
| **Project data** | Fill in what the tests need: variables, limits, DTCs. Switch a test off with a reason |
| **Builds** | Upload the ELF, HEX, BIN or IMG files of a software version |
| **History** | Results of each test over the last runs. Find tests that change with the same build |
| **Benches** | See who is online, check devices, book or block a bench, set up an agent |

## First run

1. **Builds → Upload a build.** Type the version as the ECU reports it, and choose the files.
2. **Project data.** Fill in the yellow fields. A test without its data is *Not set up* and is not run.
3. **Pipelines → New pipeline.** It already has a stage with the smoke tests and one with all tests. Add a stage
   before them with the step `flash.run`. **Check** finds mistakes, **Save** keeps it.
4. **Run.** Choose the build and the bench.

## Pipelines

A pipeline has stages, and a stage has steps. A stage runs after success, only after a failure, or always, for
example to switch the power off.

| Step | For |
|---|---|
| `flash.run` | Flash the build with a profile of the project: TRACE32, a program, or a remote computer |
| `suite.run` | Run the smoke or all tests. `only` takes components or IDs: `COM, DIAG-003` |
| `user.confirm` | Ask a person: *Is the harness connected?* Every page shows the question. **No** stops the stage |
| `cmd.run` | A program that the project file allows |
| All others | Power, CAN, UDS, variables, relays. See `steps.md` |

`${build.sw_version}`, `${build.elf}` and `${build.hex}` are the build. **Variables** of the pipeline are
`${var.name}`, and the person who starts the run can change them.

## Own tests

**New test**, or **Copy as a new test** from a platform test. The ID starts with the component:
`COM-LAMP-001`. The form offers the messages and signals of the CAN database, and the variables of the newest
ELF file. The tab **YAML** shows the same test as text.

**Try on a bench** runs the test as it is on the page, before you save it. This does not count for the history.

## Fault codes from Excel

In **Project data**, list `faults`: copy the cells in Excel, choose the first cell in the table and paste. Press the
cell in the column `inject` to say how the fault is made, and `remove` to say how it goes away.
