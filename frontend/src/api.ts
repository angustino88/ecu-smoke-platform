export type Role = 'viewer' | 'tester' | 'admin'
export interface User { id: string; name: string; username: string; role: Role }
export interface AuthConfig { authority: string; client_id: string; dev_login: boolean }

export type Verdict = 'passed' | 'failed' | 'error' | 'canceled' | 'not set up' | 'skipped' | 'not run'
export type State = Verdict | 'queued' | 'running' | 'ready' | 'invalid'

/** What one team keeps for several projects. The one above counts more. */
export interface Layer { key: string; name: string; version: string; team: string }
export interface Projects {
  projects: { name: string; title: string; layers: Layer[]; components: Record<string, string> }[]
  platform: { version: string | null; components: Record<string, string> | null }
  problems: string[]
  commit: string
  synced_at: string
}

export interface Run {
  id: number; kind: 'pipeline' | 'try' | 'check'; project: string; title: string
  pipeline_id: number | null; pipeline_version: number | null
  build_id: number | null; build_version: string; assets: string
  trigger: 'person' | 'time' | 'build'; created_by: string; created_at: string
  bench_wanted: string | null; bench: string | null
  state: 'queued' | 'running' | 'finished'
  started_at: string | null; finished_at: string | null; last_contact: string | null; canceled_by: string | null
  verdict: Verdict | null; reason: string; counts: Partial<Record<Verdict, number>>; files: Record<string, number>
  release?: Release | null // not in lists
}
/** What the release criteria of the project say about a run */
export interface Release { level: string; met: boolean; criteria: { name: string; met: boolean; open: string[]; accepted: string[] }[] }
export interface RunList { items: (Run & { unreviewed: number })[]; total: number }
export interface RunEvent { number: number; kind: string; at: string; data: Record<string, unknown> }
export interface Question { run: number; name: string; message: string; until: string; title?: string; bench?: string }
export interface EventPage { run: Run; events: RunEvent[]; more: boolean; questions: Question[] }

export interface Measurement {
  name: string; value: number; unit: string; low: number | null; high: number | null
  verdict: 'passed' | 'failed' | 'info'; samples?: [seconds: number, value: number][]
}
export interface TraceLine { time: number; bus: string; direction: string; id: number; name: string; data: string; signals: Record<string, unknown> }
/** What the bench looked like at the first failure */
export interface Evidence {
  supply?: { rail: string; voltage?: number; current?: number; problem?: string }[]
  trace?: TraceLine[]
  [other: string]: unknown
}

export type Cause = 'software' | 'test' | 'bench' | 'none'
export interface Review { cause: Cause; comment: string; ticket: string; who: string; at: string }
export interface RunTest {
  id: number; key: string; test: string; row: string; component: string; title: string
  verdict: Verdict; reason: string; duration: number
  before: Verdict | null; duration_before: number | null; change: '' | 'new failure' | 'fixed' | 'still failing'
  cause: Cause | null; reviews: Review[]; known: (Review & { run: number }) | null
  layer: string; owner: string
}
export interface RunTests { against: { id: number; build: string } | null; tests: RunTest[]; missing: string[] }
export interface RunMeasurement extends Measurement { test: string; before: number | null }
export interface TestStatistics {
  key: string; test: string; title: string; runs: number; failures: number; changes: number; duration: number; verdict: Verdict; last_run: number
}
export interface Overview {
  runs: { id: number; title: string; build: string; bench: string | null; verdict: Verdict; counts: Run['counts']; at: string; duration: number }[]
  pass_rate: number | null; pass_rate_before: number | null; runs_before: number; duration: number | null; open: number
  causes: Partial<Record<Cause | 'open', number>>
  teams: { name: string; failures: number; open: number; last_run: number }[]
  failing: TestStatistics[]; unstable: TestStatistics[]; slow: TestStatistics[]
  benches: { name: string; busy: number }[]
  components: { name: string; runs: Record<string, [passed: number, bad: number]> }[]
}
export interface PastResult { run: number; at: string; build: string; bench: string | null; row: string; verdict: Verdict; reason: string; duration: number; cause: Cause | null }
export interface TrendPoint { run: number; at: string; build: string; bench: string | null; value: number; low: number | null; high: number | null; verdict: Measurement['verdict'] }
export interface Trend { name: string; unit: string; points: TrendPoint[] }
export interface CoveredTest { id: string; row: string; title: string; component: string; verdict: Verdict | null; run: number | null }
export interface Coverage {
  references: { name: string; link: string | null; title: string; asil: string; unknown: boolean; tests: CoveredTest[] }[]
  without: CoveredTest[]; problem: string
}

export type Step = Record<string, unknown> // one entry: name and arguments
export interface Stage { name: string; when?: string; retries?: number; timeout?: string; steps: Step[] }
export interface PipelineContent { title?: string; description?: string; variables?: Record<string, unknown>; stages: Stage[] }
export interface Schedule {
  id: number; kind: 'time' | 'build'; cron: string; timezone: string; bench: string | null
  variables: Record<string, unknown>; enabled: boolean; next_at: string | null; problem: string; created_by: string
}
export interface Pipeline {
  id: number; project: string; name: string; version: number; content: PipelineContent
  changed_by: string; changed_at: string; schedules: Schedule[]
  last_run: { id: number; state: Run['state']; verdict: Verdict | null } | null
  recent: { id: number; state: Run['state']; verdict: Verdict | null }[]
}

export interface TestRow {
  key: string; id: string; row: string; title: string; component: string; level: string
  status: 'ready' | 'not set up' | 'skipped' | 'invalid'; reason: string
  references: string[]; tags: string[]; owner: string; layer: string; adjusted: string[]
}
export interface TestContent {
  id: string; title: string; level?: string; owner?: string; tags?: string[]; objective?: string; precondition?: string; references?: string[]
  methods?: string[]; design?: string[]; status?: 'draft' | 'approved'
  data?: Record<string, string>; for_each?: string | null; setup?: Step[]; steps: Step[]; teardown?: Step[]
  [other: string]: unknown
}
export interface TestDetail {
  content: TestContent; layer: string; team: string; version: number | null
  changed_by: string | null; changed_at: string | null
  values: { name: string; type: string; unit: string; about: string; value: unknown; origin: string }[]
  adjusted: string[]; replaced_by: string | null; own: { adjust: Adjustment | null; skip: string | null; references: string[] | null }
  references: string[]; links: Record<string, string>
  specification: { part: string; place: string; action: string; expected: string }[]
  results: TestRow[]
}

/** What a value or a column can be, as the tests have declared it */
export interface Parameter {
  name: string; type: string; about: string; unit: string; default: unknown
  min: number | null; max: number | null; choices: unknown[]; fields: Column[]
}
export type Column = Parameter & { needed: boolean }
export type Row = Record<string, unknown>
/** The rows come from the database of a bus */
export interface BusRows { from_bus: string; direction: 'sent' | 'received'; protected?: boolean; leave_out?: string[] }
/** Changes a test of a layer below without a copy of it */
export interface Adjustment { reason: string; level?: string; timeout?: string | number; owner?: string; values?: Row; setup?: Step[]; teardown?: Step[] }
/** Only what the project says itself. The layers below give the rest. */
export interface Own {
  values: Row; lists: Record<string, Row[] | BusRows | null>
  skip: Record<string, string>; adjust: Record<string, Adjustment>; references: Record<string, string[]>
}
export type ProjectValue = Parameter & {
  value: unknown; origin: string; said: { from: string; value: unknown }[]; tests: string[]; only: { test: string; value: unknown; from: string }[]
}
export interface ProjectList {
  name: string; about: string; fields: Column[]; rows: Row[] | BusRows | null; below: Row[] | BusRows | null
  origin: string; origins: Record<string, string[]>; tests: string[]
}
export interface Change { kind: 'skip' | 'adjust' | 'replace' | 'references'; what: string; reason: string; by: string }
export interface ProjectData {
  content: Own; version: number | null; changed_by: string | null; changed_at: string | null
  layers: (Layer & { needs: Record<string, string>; tests: number })[]
  values: ProjectValue[]; lists: ProjectList[]; changes: Change[]; hints: string[]
  writable: { variables: string[]; identifiers: number[]; routines: number[] }
}
export interface StepInfo { name: string; about: string; short: string | null; schema: Schema }
export interface Schema {
  type?: string; anyOf?: Schema[]; enum?: string[]; pattern?: string; items?: Schema; description?: string
  default?: unknown; examples?: unknown[]; properties?: Record<string, Schema>; required?: string[]
}
export interface Names {
  variables: string[]; messages: Record<string, string[]>; rails: string[]; lines: string[]; hosts: string[]
  buses: string[]; commands: string[]; profiles: string[]; blocks: Record<string, Record<string, unknown>>
  values: string[]; lists: string[]; components: string[]
}
export interface PlannedStage { key: string; status: TestRow['status']; reason: string; needs: string[] }

export interface Build {
  id: number; project: string; version: string; note: string; complete: boolean; variables: number | null
  created_by: string; created_at: string; runs: number
  files: { id: number; name: string; kind: string; size: number; sha256: string }[]
}
export interface Bench {
  name: string; title: string; simulated: boolean; capabilities: string[]; registered: boolean; online: boolean
  last_seen: string | null; info: { agent?: string; framework?: string; system?: string }
  devices: Record<string, string>; checked_at: string | null; blocked: string
  booked_by: string | null; booked_until: string | null; run: { id: number; title: string; started_at: string; usual: number | null } | null
}
export interface Past {
  id: number; title: string; kind: Run['kind']; project: string; build: string
  state: 'running' | 'finished'; verdict: Verdict | null; started_at: string; finished_at: string | null
}
/** What the benches have done, and what waits for them */
export interface Activity {
  since: string; until: string; benches: Record<string, Past[]>
  waiting: { id: number; title: string; project: string; bench_wanted: string | null; created_by: string; created_at: string }[]
}
export interface History {
  runs: { id: number; build: string; verdict: Verdict; at: string }[]
  tests: { key: string; title: string; component: string; verdicts: Record<string, Verdict> }[]
}
export interface Version { version: number; by: string; at: string; content: Record<string, unknown> }
export interface Assets {
  repository: string; branch: string
  snapshots: { commit: string; message: string; synced_at: string; problems: string[] }[]
}
export interface Person { id: string; name: string; username: string; role: Role; active: boolean; last_login_at: string }
export interface AuditEntry { at: string; who: string; action: string; target: string }

const BASE = '/api/v1'
const OFFLINE = 'The server cannot be reached. Check your connection.'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

function errorFrom(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return new ApiError(status, detail)
  if (Array.isArray(detail)) {
    const lines = (detail as { loc: unknown[]; msg: string }[]).map((d) => `${d.loc.slice(1).join('.')}: ${d.msg}`)
    return new ApiError(status, lines.join('\n'))
  }
  return new ApiError(status, `The server reported an error (${status}).`)
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method }
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(body)
  }
  const response = await fetch(BASE + path, init).catch(() => { throw new ApiError(0, OFFLINE) })
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/auth/')) dispatchEvent(new Event('session-ended'))
    throw errorFrom(response.status, await response.json().catch(() => null))
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const get = <T>(path: string) => call<T>('GET', path)
export const e = encodeURIComponent

/** Not with fetch, because that does not tell how much has been sent. */
export function upload(path: string, file: File, onProgress: (share: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', BASE + path)
    xhr.upload.onprogress = (event) => onProgress(event.loaded / (event.total || 1))
    xhr.onload = () => {
      if (xhr.status < 300) return resolve()
      let parsed: unknown = null
      try { parsed = JSON.parse(xhr.responseText) } catch { /* not from the API */ }
      reject(errorFrom(xhr.status, parsed))
    }
    xhr.onerror = () => reject(new ApiError(0, OFFLINE))
    xhr.send(file)
  })
}
