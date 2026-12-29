/** From the events of a run to what the page shows. The same for a run that goes on and an old one. */
import type { Evidence, Measurement, Question, Run, RunEvent, State, Verdict } from '../api'

export interface StepLine {
  name: string; text: string; expected: string; detail: string; verdict: Verdict | ''; depth: number; phase: string
  start: number; duration: number; log: string[]; measurements?: Measurement[]
}
export interface Part { key: string; id: string; title: string; state: State; reason: string; duration: number; warnings: string[]; steps: StepLine[]; at: string }
export interface Test extends Part { stage: string; component: string; evidence?: Evidence; references?: string[]; owner?: string }
export interface StagePart extends Part { total: number; attempts: number }
export interface Live {
  last: number
  stages: StagePart[]
  tests: Map<string, Test> // by stage and test
  devices: { device: string; text: string; works: boolean }[]
  now: { place: string; text: string; at: string } | null // a slow step that goes on
}

export const EMPTY: Live = { last: 0, stages: [], tests: new Map(), devices: [], now: null }
export const placeOf = (data: Record<string, unknown>) => (data.test ? `${data.stage}/${data.test}` : String(data.stage))

export function add(before: Live, events: RunEvent[]): Live {
  if (!events.length) return before
  const live: Live = { ...before, stages: [...before.stages], tests: new Map(before.tests), devices: [...before.devices] }
  for (const event of events) {
    if (event.number <= live.last) continue
    live.last = event.number
    one(live, event)
  }
  return live
}

function one(live: Live, { kind, data, at }: RunEvent) {
  const place = placeOf(data)
  const stage = (): StagePart => {
    const index = live.stages.findIndex((s) => s.key === data.stage)
    const id = String(data.stage)
    const next: StagePart = index < 0
      ? { key: id, id, title: id, state: 'running', reason: '', duration: 0, warnings: [], steps: [], at, total: 0, attempts: 1 }
      : { ...live.stages[index]! }
    live.stages.splice(index < 0 ? live.stages.length : index, 1, next)
    return next
  }
  const test = (): Test => {
    const next: Test = {
      ...(live.tests.get(place) ?? { key: place, id: String(data.test), title: '', state: 'running', reason: '', duration: 0, warnings: [], steps: [], at, stage: String(data.stage), component: '' }),
    }
    live.tests.set(place, next)
    return next
  }
  const result = () => ({ state: data.verdict as Verdict, reason: String(data.reason ?? ''), duration: Number(data.duration ?? 0), warnings: (data.warnings as string[] | undefined) ?? [] })
  switch (kind) {
    case 'stage_started': Object.assign(stage(), { total: Number(data.tests ?? 0) }); break
    case 'stage_finished': Object.assign(stage(), result(), { attempts: Number(data.attempts ?? 1) }); live.now = null; break
    case 'test_started': Object.assign(test(), { title: data.title, component: data.component, state: 'running' }); live.now = null; break
    case 'test_finished': Object.assign(test(), result(), { title: data.title, component: data.component, evidence: data.evidence, references: data.references, owner: data.owner }); live.now = null; break
    case 'step_started': live.now = { place, text: String(data.text), at }; break
    case 'step': {
      const part = data.test ? test() : stage()
      part.steps = [...part.steps, data as unknown as StepLine]
      live.now = null
      break
    }
    case 'device': live.devices.push(data as Live['devices'][number]); break
  }
}

export const isBad = ({ state }: { state: State }) => state === 'failed' || state === 'error'

/** Where a person wants to look first: the first problem, else what goes on, else the first */
export function first(live: Live): string | null {
  const tests = [...live.tests.values()]
  const found = tests.find(isBad) ?? live.stages.find(isBad) ?? tests.findLast((t) => t.state === 'running') ?? live.stages.findLast((s) => s.state === 'running') ?? tests[0] ?? live.stages[0]
  return found?.key ?? null
}

export interface BenchState { name: string; registered: boolean; online: boolean; blocked: string; booked_by: string | null; capabilities: string[]; run: { id: number } | null }

/** Why a run does not start yet */
export function whyWaiting(run: Pick<Run, 'bench_wanted' | 'kind' | 'created_by'>, benches: BenchState[]): string {
  const possible = run.bench_wanted ? benches.filter((b) => b.name === run.bench_wanted) : benches
  const reasons = possible.map((b) =>
    !b.registered ? `${b.name} has no agent yet`
    : !b.online ? `${b.name} is offline`
    : b.blocked && run.kind !== 'check' ? `${b.name} is blocked: ${b.blocked}`
    : b.booked_by && b.booked_by !== run.created_by ? `${b.name} is booked by ${b.booked_by}`
    : b.run ? `${b.name} works on run ${b.run.id}`
    : '')
  return reasons.includes('') ? 'Starts in a moment.' : `${reasons.join('. ')}.`
}

export const openQuestions = (questions: Question[], now: number) => questions.filter((q) => Date.parse(q.until) > now)
