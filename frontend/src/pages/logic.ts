/** Small rules of the pages, without React, so that they are easy to test */
import type { History } from '../api'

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
