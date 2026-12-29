/** Small rules of the pages, without React, so that they are easy to test */
import type { Cause, History } from '../api'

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
