# Server

```
browser ──HTTPS──> web (nginx) ──> backend (FastAPI) ──> PostgreSQL   runs, tests, pipelines, results
bench PC ─HTTPS──>                  worker, beat (Celery) ─> Redis    only IDs of jobs
```

The agent on a bench PC always starts the conversation. The PC needs no open port.

## Start

Needs Docker with Compose.

```
cp .env.example .env      # then fill it in
docker compose up --build -d
```

The page is on http://localhost:8080. The tests are loaded from Git within one minute. Later,
**Settings → Load from Git** loads a newer version.

To try the tool on one PC, set `DEV_LOGIN=true` and leave the two `AAD_` IDs empty. Everybody can then sign
in with any name and role. The server refuses to start with both kinds of login.

## Settings (`.env`)

| Name | Default | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | | Needed |
| `ASSETS_REPOSITORY`, `ASSETS_BRANCH` | `main` | Git address of the tests, projects and benches |
| `ASSETS_TOKEN` | | Token that can only read this repository |
| `ASSETS_PATH` | | Instead of the address: a Git folder on this PC |
| `AAD_TENANT_ID`, `AAD_CLIENT_ID` | | Login with Microsoft |
| `AAD_ALLOWED_DOMAINS` | `[]` (all of the tenant) | `["example.com"]` |
| `ADMINS` | `[]` | User names that are administrators from the first sign-in on |
| `DEFAULT_ROLE` | `viewer` | Role of new people |
| `BIND_ADDRESS`, `PORT`, `HTTPS_PORT` | `127.0.0.1`, 8080, 8443 | `0.0.0.0` lets other PCs reach the server |
| `CERTS_PATH` | | Folder with `server.crt` and `server.key`. The server then only speaks HTTPS |
| `DATA_PATH` | volume `data` | Builds, reports and bus logs |
| `LOG_JSON` | false | One JSON object for each line of the log, after the few lines of the start |
| `KEEP_DAYS` | 180 | Then files and steps of a run are deleted. The result and the history stay |
| `LOST_AFTER_MINUTES` | 10 | Without contact, a run is given up and its bench is blocked |

## Login with Microsoft

Register an application in Entra ID, platform **Single-page application**, redirect address
`https://<server>/`. It needs no secret and no permission besides `openid` and `profile`. HTTPS is needed,
except on `localhost`.

## Roles

| Role | Can |
|---|---|
| Viewer | Look at everything |
| Tester | Also start and cancel runs, answer questions, review failures, edit tests, pipelines and project data, upload builds, book and block benches |
| Administrator | Also set up agents, give roles, load the assets, and use the step `remote.run` on the web page |

## How a run gets to a bench

1. A person, a time or a new build starts a pipeline. The server checks every step first and writes down
   everything that decides the result: pipeline, tests, project data, build and Git commit.
2. An agent asks for work. It gets the oldest run that its bench can do. PostgreSQL locks the run, so no
   other agent gets it. A bench never has two runs.
3. The agent loads the files, compares the SHA-256 of the build and starts the run in an own process. Each
   step is sent to the server, and the page shows it within a second or two.

| What happens | Result |
|---|---|
| The network or the server is gone | The run goes on. Events and files are sent later |
| Longer than `LOST_AFTER_MINUTES` | Error, and the bench is blocked. A late result still counts |
| The test program crashes | The agent switches the ECU off. Error, and the bench is blocked |
| The PC restarts during a run | The same, after the next start of the agent |
| A scheduled run still waits when the next one starts | The newer one replaces it |
| The server was off at a scheduled time | The run starts once, when the server is back |

Nothing starts again by itself after an error, because the ECU can be half flashed. A blocked bench only does
**Check devices** until somebody presses **Free the bench**.

## What is where

| In Git (`ecu-smoke-assets`) | On the web page |
|---|---|
| Layers with their tests and defaults, bench files, CAN databases, Python files | Own tests of a project |
| `layers`, `writable`, `commands`, `flash`, buses, UDS addresses | Values, lists, changes to shared tests and switched-off tests of a project |
| | Pipelines and their times |

What can damage hardware or run programs stays in Git, where a second person reviews it. The page keeps every
version of what people edit.

## Monitoring

| Address | Answer |
|---|---|
| `/api/health` | 200 when the server process runs |
| `/api/ready` | 200 when it also reaches the database. For a load balancer |
| `/api/metrics` | Numbers for Prometheus. Only in the network of the containers: `http://backend:8000/api/metrics` |

These numbers are worth an alarm:

| Name | Alarm when |
|---|---|
| `smoke_bench_online{bench}` | 0 for longer than a restart of the PC takes |
| `smoke_bench_blocked{bench}` | 1: nothing runs there until somebody has looked |
| `smoke_queue_oldest_seconds` | Longer than your longest run |
| `smoke_schedules_broken` | Above 0: a time could not start its pipeline |

Every answer has a number in the header `X-Request-ID`. When the server makes a mistake, the page shows this number,
and the log has it too: `docker compose logs backend | grep -A 40 <number>`.

## Backup

Save the database and the volume `data`:

```
docker compose exec -T postgres pg_dump -U smoke -Fc smoke > smoke.dump
```

## Update

```
git pull
docker compose up --build -d
```

Update the agents too: the server checks the steps with its own version of the framework, and the page
**Benches** shows the version of each agent.
