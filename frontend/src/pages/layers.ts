/** Base team, customer team and project team: who has said what. No React here, so that it is easy to test. */
import type { Adjustment, Change, Layer, Own, Parameter, ProjectValue } from '../api'
import { cell, hexed, inline, show } from '../steps/form'

const OWN = ['project', 'web'] // the file in Git, or the page
export const isOwn = (origin: string) => OWN.includes(origin)

export function layerName(origin: string, layers: Layer[]): string {
  if (isOwn(origin)) return 'This project'
  if (origin === 'default') return 'Default'
  return layers.find((layer) => layer.key === origin)?.name ?? origin
}

/** `web: The bench needs longer` */
export function decision(text: string): { by: string; reason: string } {
  const [, by = '', reason = text] = /^([\w-]+): ([\s\S]*)$/.exec(text) ?? []
  return { by, reason }
}

export function adjustedBy(text: string, nameOf: (origin: string) => string): { who: string; reason: string } {
  const { by, reason } = decision(text)
  return { who: isOwn(by) ? 'Adjusted for this project' : `Adjusted by ${nameOf(by)}`, reason }
}

/** `COM-*`, `FM-002` or `FM-002[LampOpen]` */
export function chosen(choice: string, test: string): boolean {
  const parts = choice.split('[')[0]!.split('*').map((part) => part.replace(/[^\w-]/g, ''))
  return new RegExp(`^${parts.join('.*')}$`).test(test)
}

// ---- Values

export interface Below { value: unknown; from: string }

/** What counts when the project says nothing */
export function below({ said, default: preset }: Pick<ProjectValue, 'said' | 'default'>): Below | null {
  const given = said.findLast((s) => !isOwn(s.from))
  if (given && given.value !== null) return given
  return preset === null ? null : { value: preset, from: 'default' }
}

const TEXTS = ['text', 'message', 'signal', 'variable', 'rail', 'line', 'time', 'bytes']
const HEX = ['did', 'dtc', 'dtcs']
const NUMBERS = ['number', 'count']
const hex = (text: string) => (/^(0x[0-9a-f]+|\d+)$/i.test(text) ? hexed(Number(text), 'did') : text)

/** What a person has typed, as the type wants it: 1.10 is a number, but not the name of a message */
export function typed(text: string, { type, name }: Pick<Parameter, 'type' | 'name'>): unknown {
  const trimmed = text.trim()
  if (!trimmed) return undefined
  if (trimmed.includes('${') || TEXTS.includes(type)) return trimmed
  if (type === 'dtcs') return trimmed.replace(/[[\]]/g, '').split(',').map((item) => hex(item.trim())).filter(Boolean)
  if (HEX.includes(type)) return hex(trimmed)
  if (NUMBERS.includes(type)) return Number.isFinite(Number(trimmed)) ? Number(trimmed) : trimmed
  return cell(text, name)
}

/** As people write it: the server knows 0xF190 as 61840 */
export function written(value: unknown, type = ''): string {
  if (value === true || value === false) return value ? 'Yes' : 'No'
  if (Array.isArray(value) && !value.length) return 'none'
  const known = HEX.includes(type) ? hexed(value, 'did') : value
  return known !== null && typeof known === 'object' && !Array.isArray(known) ? inline(known) : show(known)
}

const FACTOR: Record<string, number> = { ms: 0.001, s: 1, min: 60, h: 3600 }

/** 500ms, 300ms + 1s or 300ms * 0.5 */
export function seconds(text: string): number | null {
  let sum = 0
  for (const part of text.split('+')) {
    const [, number, unit, factor] = /^\s*(\d+(?:\.\d+)?)\s*(ms|s|min|h)(?:\s*\*\s*(\d+(?:\.\d+)?))?\s*$/.exec(part) ?? []
    if (!number) return null
    sum += Number(number) * FACTOR[unit!]! * Number(factor ?? 1)
  }
  return sum
}

/** What is wrong with a value, as soon as it is typed. The server checks it again before it is saved. */
export function problemOf(value: unknown, { type, min, max, choices, unit }: Pick<Parameter, 'type' | 'min' | 'max' | 'choices' | 'unit'>): string {
  if (value === undefined || value === null || (typeof value === 'string' && value.includes('${'))) return ''
  let size: number | null = null
  if (NUMBERS.includes(type)) {
    if (typeof value !== 'number') return 'This is not a number'
    if (type === 'count' && !Number.isInteger(value)) return 'This is not a whole number'
    size = value
  }
  if (type === 'time') {
    size = seconds(String(value))
    if (size === null) return 'Write a time with its unit: 500ms'
  }
  if (type === 'bytes' && !/^([0-9a-f]{2}[\s:]*)*$/i.test(String(value))) return 'Write bytes: 22 F1 90'
  if (type === 'did' || type === 'dtc') {
    if (!/^(0x[0-9a-f]+|\d+)$/i.test(String(value))) return `Write a number: ${EXAMPLE[type]}`
  }
  if (choices.length && !choices.includes(value)) return `Choose one of ${choices.join(', ')}`
  const what = type === 'time' ? 's' : unit
  if (size !== null && min !== null && size < min) return `At least ${min} ${what}`.trim()
  if (size !== null && max !== null && size > max) return `At most ${max} ${what}`.trim()
  return ''
}

export function limitsOf({ type, min, max, unit }: Pick<Parameter, 'type' | 'min' | 'max' | 'unit'>): string {
  const what = type === 'time' ? 's' : unit
  if (min !== null && max !== null) return `${min} to ${max} ${what}`.trim()
  if (min !== null) return `At least ${min} ${what}`.trim()
  return max === null ? '' : `At most ${max} ${what}`.trim()
}

export const EXAMPLE: Record<string, string> = { time: '500ms', did: '0xF190', dtc: '0x9A0101', dtcs: '0x9A0101, 0x9A0102', bytes: '22 F1 90' }

// ---- Decisions about tests of a layer below

/** What an adjustment changes, in a few words */
export function summary({ level, timeout, owner, values, setup, teardown }: Adjustment): string {
  return [
    ...Object.entries(values ?? {}).map(([name, value]) => `${name} = ${written(value)}`),
    level && `Level ${level}`, timeout !== undefined && `At most ${typeof timeout === 'number' ? `${timeout} s` : timeout}`, owner && `Owner ${owner}`,
    setup?.length && 'More steps before the test', teardown?.length && 'More steps after the test',
  ].filter(Boolean).join(', ')
}

/** What this project has decided, also if it is not saved yet */
export function decisions({ skip, adjust, references }: Own): (Change & { more: string })[] {
  return [
    ...Object.entries(adjust).map(([what, given]) => ({ kind: 'adjust' as const, what, reason: given.reason, more: summary(given) })),
    ...Object.entries(skip).map(([what, reason]) => ({ kind: 'skip' as const, what, reason, more: '' })),
    ...Object.entries(references).map(([what, names]) => ({ kind: 'references' as const, what, reason: names.join(', '), more: '' })),
  ].map((d) => ({ ...d, by: 'project' })).toSorted((a, b) => a.what.localeCompare(b.what))
}

/** An older version of the page did not know all parts. */
export const whole = (content: Partial<Own>): Own => ({ values: {}, lists: {}, skip: {}, adjust: {}, references: {}, ...content })

/** Sets a part, or takes it out */
export function put<T>(all: Record<string, T>, key: string, value: T | undefined): Record<string, T> {
  const next = { ...all }
  if (value === undefined) delete next[key]
  else next[key] = value
  return next
}
