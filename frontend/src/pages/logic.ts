/** Small rules of the pages, without React, so that they are easy to test */
import type { Bench, Cause, History, Past, Run } from '../api'
import { ago, duration } from '../ui/time'

export const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
const EVERY = { '*': 'every day', '1-5': 'Monday to Friday' }

/** Simple times in words. Others stay as they are. */
export function words(cron: string): string {
  const match = /^(\d+) (\d+) \* \* (\*|1-5|[0-6])$/.exec(cron)
  if (!match) return cron
  const day = EVERY[match[3] as keyof typeof EVERY] ?? DAYS[Number(match[3])]
  return `${match[2]!.padStart(2, '0')}:${match[1]!.padStart(2, '0')}, ${day}`
}

const KINDS: Record<string, string> = { axf: 'elf', out: 'elf', s19: 'srec', s28: 'srec', s37: 'srec' }

/** From the ending of the file. The second HEX file is hex2. */
export function kinds(names: string[]): string[] {
  const used = new Set<string>()
  return names.map((name) => {
    const ending = name.split('.').pop()!.toLowerCase().replace(/[^a-z0-9]/g, '')
    const base = KINDS[ending] ?? (/^[a-z]/.test(ending) && name.includes('.') ? ending : 'file')
    let kind = base
    for (let n = 2; used.has(kind); n++) kind = `${base}${n}`
    used.add(kind)
    return kind
  })
}

/** How often the result has changed although the software was the same */
export function changes(test: History['tests'][number], runs: History['runs']): number {
  let found = 0
  const last = new Map<string, string>()
  for (const run of runs) {
    const verdict = test.verdicts[run.id]
    if (verdict !== 'passed' && verdict !== 'failed') continue
    const before = last.get(run.build)
    if (before && before !== verdict) found++
    last.set(run.build, verdict)
  }
  return found
}

export const CAUSE: Record<Cause, { name: string; about: string }> = {
  software: { name: 'Software of the ECU', about: 'A real defect of the build' },
  test: { name: 'Test or its data', about: 'The test is wrong, or the project data is' },
  bench: { name: 'Bench', about: 'Wiring, supply, tools or the network' },
  none: { name: 'No problem', about: 'Known and accepted' },
}

/** The search for the page of runs, from the address to the server */
export function runQuery(address: URLSearchParams, project: string, size: number): string {
  const query = new URLSearchParams({ project, size: String(size) })
  for (const key of ['q', 'pipeline', 'bench', 'trigger', 'page']) if (address.get(key)) query.set(key, address.get(key)!)
  const show = address.get('show')
  if (show === 'going') query.set('state', 'running')
  else if (show === 'waiting') query.set('state', 'queued')
  else if (show === 'failed') { query.append('verdict', 'failed'); query.append('verdict', 'error') }
  else if (show) query.set('verdict', show)
  return query.toString()
}

/** For a spreadsheet. A cell that starts like a formula stays a text. */
export const csv = (rows: (string | number | null)[][]) =>
  rows.map((row) => row.map((value) => {
    const text = typeof value === 'string' && /^[=+\-@\t]/.test(value) ? `'${value}` : String(value ?? '')
    return /[",\n;]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
  }).join(',')).join('\r\n')

export function download(name: string, text: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/csv' }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export interface Line { kind: 'same' | 'new' | 'old'; text: string }

/** Line by line what is new and what is gone (longest common part) */
export function compare(before: string, after: string): Line[] {
  const a = before.trimEnd().split('\n'), b = after.trimEnd().split('\n')
  const common = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1))
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) common[i]![j] = a[i] === b[j] ? common[i + 1]![j + 1]! + 1 : Math.max(common[i + 1]![j]!, common[i]![j + 1]!)
  const lines: Line[] = []
  let i = 0, j = 0
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { lines.push({ kind: 'same', text: a[i++]! }); j++ }
    else if (i < a.length && (j === b.length || common[i + 1]![j]! >= common[i]![j + 1]!)) lines.push({ kind: 'old', text: a[i++]! })
    else lines.push({ kind: 'new', text: b[j++]! })
  }
  return lines
}

/** How far a run is, from the time that the last ones needed. It never says 100 % before the end. */
export function progress(started: string, usual: number, now: number): { share: number; text: string } {
  const seconds = Math.max(0, (now - Date.parse(started)) / 1000), left = usual - seconds
  return { share: Math.min(0.98, seconds / Math.max(usual, 1)), text: left > 0 ? `About ${duration(left < 60 ? Math.ceil(left / 10) * 10 : Math.ceil(left / 60) * 60)} left` : 'Takes longer than usual' }
}

const WIRES = { power: 'Supply', bus: 'CAN', debugger: 'Debugger', line: 'Lines', remote: 'Other computers' }
export type Wire = keyof typeof WIRES

/** What connects the PC of a bench with its ECU: from `rail:KL30` and `power` to Supply with KL30 */
export function wires(capabilities: string[]): { kind: Wire; name: string; items: string[] }[] {
  const found = new Map<Wire, string[]>()
  for (const capability of capabilities) {
    const [first, item] = capability.split(':') as [string, string | undefined]
    const kind = (first === 'rail' ? 'power' : first) as Wire
    if (!(kind in WIRES)) continue
    found.set(kind, [...(found.get(kind) ?? []), ...(item ? [item] : [])])
  }
  return (Object.keys(WIRES) as Wire[]).filter((kind) => found.has(kind)).map((kind) => ({ kind, name: WIRES[kind], items: found.get(kind)! }))
}

/** Share of the tests that have passed, without those that did not run */
export function passedShare({ counts }: { counts: Run['counts'] }): number | null {
  const passed = counts.passed ?? 0, ran = passed + (counts.failed ?? 0) + (counts.error ?? 0)
  return ran ? passed / ran : null
}

/** How many runs ended on each of the last days, the oldest day first */
export function perDay(runs: { at: string }[], days: number, now = Date.now()): number[] {
  const result = Array.from({ length: days }, () => 0)
  for (const run of runs) {
    const back = Math.floor((now - Date.parse(run.at)) / 86_400_000)
    if (back >= 0 && back < days) result[days - 1 - back]!++
  }
  return result
}

/** The same for one test over its runs */
export function passedOf(test: History['tests'][number]): number | null {
  const ran = Object.values(test.verdicts).filter((v) => v === 'passed' || v === 'failed' || v === 'error')
  return ran.length ? ran.filter((v) => v === 'passed').length / ran.length : null
}

export type Group = 'free' | 'busy' | 'blocked' | 'away'
export const groupOf = (b: Pick<Bench, 'registered' | 'online' | 'blocked' | 'run'>): Group => (!b.registered || !b.online ? 'away' : b.blocked ? 'blocked' : b.run ? 'busy' : 'free')

/** What a bench does, in one word or two and in one line */
export function benchLine(b: Bench, now: number, me: string): { group: Group; short: string; text: string } {
  const group = groupOf(b)
  if (!b.registered) return { group, short: 'no agent', text: 'No agent yet' }
  if (group === 'away') return { group, short: 'offline', text: b.run ? `Run ${b.run.id}, no contact` : b.last_seen ? `Last seen ${ago(b.last_seen, now)}` : 'Offline' }
  if (group === 'blocked') return { group, short: 'blocked', text: b.blocked }
  if (b.run) {
    const left = b.run.usual ? progress(b.run.started_at, b.run.usual, now).text : ''
    return { group, short: `run ${b.run.id}`, text: `Run ${b.run.id}${left && `, ${left.replace('About ', '').replace('Takes ', '')}`}` }
  }
  return b.booked_by ? { group, short: 'booked', text: `Booked by ${b.booked_by === me ? 'you' : b.booked_by}` } : { group, short: 'free', text: 'Free' }
}

/** How many of the newest runs of a bench have failed, one after the other. A canceled run says nothing. */
export function failedInARow(past: Past[]): number {
  const ended = past.filter((r) => r.state === 'finished' && r.verdict !== 'canceled')
  return ended.length - 1 - ended.findLastIndex((r) => r.verdict === 'passed')
}

/** The benches for a short list. Free and offline ones give way first, and the order stays as it was. */
export function mostActive(benches: Bench[], most: number): Bench[] {
  const rank: Group[] = ['busy', 'blocked', 'free', 'away']
  const kept = new Set(benches.toSorted((a, b) => rank.indexOf(groupOf(a)) - rank.indexOf(groupOf(b))).slice(0, most))
  return benches.filter((b) => kept.has(b))
}
