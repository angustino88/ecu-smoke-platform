/** Between the steps in a file and the fields of a form. No React here, so that it is easy to test. */
import { parse, stringify } from 'yaml'
import type { Names, Schema, Step, StepInfo } from '../api'

export type Args = Record<string, unknown>
export type Kind = 'text' | 'choice' | 'switch' | 'list' | 'steps' | 'yaml'
export interface FieldInfo {
  name: string; kind: Kind; required: boolean; options: string[]; about: string; example: string; number: boolean
}

const USE = 'use'

/** What a step can have: from its description, or from the inputs of a block */
export function fieldsOf(name: string, args: Args, infos: StepInfo[], blocks: Names['blocks']): FieldInfo[] {
  if (name === USE) {
    const inputs = Object.entries(blocks[String(args.block)] ?? {})
    return inputs.map(([input, preset]) => ({
      name: input, kind: 'text', required: preset === null, options: [], about: '',
      example: preset === null ? '' : inline(preset), number: true,
    }))
  }
  const schema = infos.find((info) => info.name === name)?.schema
  return Object.entries(schema?.properties ?? {}).map(([key, value]) => field(key, value, schema?.required?.includes(key) ?? false))
}

function field(name: string, schema: Schema, required: boolean): FieldInfo {
  const main = schema.anyOf?.find((s) => s.type !== 'null') ?? schema
  const is = (type: string) => main.type === type
  const kind: Kind = name === 'steps' ? 'steps'
    : main.enum ? 'choice'
    : is('boolean') ? 'switch'
    : is('array') ? (main.items?.type === 'object' ? 'yaml' : 'list')
    : is('object') ? 'yaml'
    : 'text'
  const time = main.pattern?.includes('ms|s|min')
  const preset = schema.default
  const example = preset !== undefined && preset !== null && preset !== '' && !(Array.isArray(preset) && !preset.length)
    ? time && typeof preset === 'number' ? `${preset} s` : show(hexed(preset, name))
    : main.examples?.length ? `for example ${main.examples[0]}` : ''
  return { name, kind, required, options: main.enum ?? [], about: schema.description ?? '', example, number: is('number') || is('integer') }
}

const shortOf = (name: string, infos: StepInfo[]) =>
  name === USE ? 'block' : infos.find((info) => info.name === name)?.short ?? null

/** `wait: 1s` is the same as `wait: {time: 1s}` */
export function open(step: Step, infos: StepInfo[]): { name: string; args: Args } {
  const [name, value] = Object.entries(step)[0] ?? ['', null]
  if (value === null || value === undefined) return { name, args: {} }
  if (typeof value === 'object' && !Array.isArray(value)) return { name, args: value as Args }
  return { name, args: { [shortOf(name, infos) ?? 'value']: value } }
}

/** In the shortest way, as a person would write it */
export function close(name: string, args: Args, infos: StepInfo[]): Step {
  const filled = Object.fromEntries(Object.entries(args).filter(([, value]) => value !== undefined && value !== ''))
  const keys = Object.keys(filled)
  const short = shortOf(name, infos)
  if (!keys.length) return { [name]: null }
  if (keys.length === 1 && keys[0] === short && typeof filled[short] !== 'object') return { [name]: filled[short] }
  return { [name]: filled }
}

/** A field without anything is left out. ${names} stay a text. */
export function read(text: string, info: Pick<FieldInfo, 'kind' | 'number'>): unknown {
  if (info.kind === 'list') {
    const items = text.split(',').map((item) => item.trim()).filter(Boolean)
    return items.length ? items : undefined
  }
  const trimmed = text.trim()
  if (!trimmed) return undefined
  if (info.number && /^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed)
  return text
}

export const show = (value: unknown): string =>
  value === undefined || value === null ? '' : Array.isArray(value) && value.every((v) => typeof v !== 'object') ? value.join(', ') : typeof value === 'object' ? inline(value) : String(value)

// ---- YAML

const HEX_KEY = /(^|_)(did|dtc|routine)s?$|^(id|replaced)$/

/** Identifiers and fault codes as people know them: 0xF190 and not 61840 */
export function hexed<T>(value: T, key = ''): T {
  if (typeof value === 'number' && HEX_KEY.test(key) && Number.isInteger(value) && value >= 0) {
    const digits = value.toString(16).toUpperCase()
    return `0x${digits.padStart(digits.length > 4 ? 6 : digits.length > 2 ? 4 : 2, '0')}` as T
  }
  if (Array.isArray(value)) return value.map((item) => hexed(item, key)) as T
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, hexed(v, k)])) as T
  }
  return value
}

const unquoted = (yaml: string) => yaml.replace(/"(0x[0-9A-Fa-f]+)"/g, '$1')

export const toYaml = (value: unknown) => unquoted(stringify(hexed(value), { lineWidth: 110 }))
export const inline = (value: unknown) =>
  unquoted(stringify(value, { collectionStyle: 'flow', lineWidth: 0 })).trim()
export const fromYaml = (text: string) => hexed(parse(text) as unknown)

/** What was typed into a cell or a value: 5, 0xF190, [1, 2] or a text */
export function cell(text: string, key = ''): unknown {
  if (!text.trim()) return undefined
  try { return hexed(parse(text) as unknown, key) } catch { return text }
}
