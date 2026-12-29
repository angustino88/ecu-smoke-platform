/** The rows of a list: those of the layers below, and what the project adds or changes. No React here. */
import type { BusRows, Column, Own, ProjectList, Row } from '../api'
import { typed } from './layers'

type Rows = ProjectList['rows']
export const isBus = (rows: Rows | undefined): rows is BusRows => Boolean(rows) && !Array.isArray(rows)

export interface Merged {
  name: string
  below?: Row // as the project gets it
  own?: Row // only what the project says about it
  index: number // in the own rows, or -1
}

const nameOf = (row: Row) => (row.name === undefined || row.name === null ? '' : String(row.name))
const named = (rows: Row[]) => rows.every((row) => nameOf(row))

/** Rows with the same name are one row. The server does the same before each run. */
export function merged(below: Rows | undefined, own: Rows | undefined): Merged[] {
  const mine = Array.isArray(own) ? own : []
  // Rows without names cannot be put together, so the own ones count in place of them.
  const theirs = Array.isArray(below) && (named(below) || !mine.length) ? below : []
  const all: Merged[] = theirs.map((row) => ({ name: nameOf(row), below: row, index: -1 }))
  mine.forEach((row, index) => {
    const same = nameOf(row) && all.find((r) => r.name === nameOf(row) && r.index < 0)
    if (same) Object.assign(same, { own: row, index })
    else all.push({ name: nameOf(row), own: row, index })
  })
  return all
}

/** One cell. A row of a layer below gets an own part, which has only its name and the changes. */
export function change(own: Row[], row: Merged, key: string, value: unknown): Row[] {
  if (row.index < 0) return value === undefined || key === 'name' ? own : [...own, { name: row.name, [key]: value }]
  const next = { ...own[row.index], [key]: value }
  if (value === undefined) delete next[key]
  const same = row.below && !Object.keys(next).some((k) => k !== 'name')
  return same ? own.toSpliced(row.index, 1) : own.with(row.index, next)
}

/** The declared columns first, in their order, and then the others that a row has */
export function columnsOf(fields: Column[], rows: Merged[]): Column[] {
  const known = new Set(['name', 'leave_out', ...fields.map((f) => f.name)])
  const others = [...new Set(rows.flatMap((r) => Object.keys({ ...r.below, ...r.own })))].filter((name) => !known.has(name))
  return [column('name', 'text'), ...fields.filter((f) => f.name !== 'name'), ...others.map((name) => column(name))]
}

export const column = (name: string, type = 'any'): Column =>
  ({ name, type, about: '', unit: '', default: null, min: null, max: null, choices: [], fields: [], needed: false })

/** Cells copied from Excel come as lines with tabs. They fill the table from the chosen cell on. */
export function paste(below: Rows, own: Row[], columns: Column[], text: string, atRow: number, atColumn: number): Row[] {
  let next = own
  text.replace(/\r?\n$/, '').split(/\r?\n/).forEach((line, down) => {
    const cells: Row = {}
    line.split('\t').forEach((value, right) => {
      const info = columns[atColumn + right]
      if (info) cells[info.name] = typed(value, info)
    })
    const at = () => merged(below, next)[atRow + down]
    if (!at()) next = [...next, cells]
    else for (const [key, value] of Object.entries(cells)) next = change(next, at()!, key, value)
  })
  return next
}

/** What cannot be saved. The server would take a list with a row without a name as a new list. */
export function unfinished(own: Own, lists: ProjectList[]): string[] {
  return lists.flatMap(({ name, below }) => {
    const rows = own.lists[name]
    return Array.isArray(rows) && Array.isArray(below) && below.length && !named(rows) ? [`${name}: each row needs a name, because the rows of all layers are put together by it.`] : []
  })
}

/** Without empty rows, and without values and lists that say nothing */
export function tidy(own: Own): Own {
  const lists = Object.entries(own.lists).map(([name, rows]) => [name, Array.isArray(rows) ? rows.filter((row) => Object.values(row).some((v) => v !== undefined && v !== '')) : rows] as const)
  const values = Object.fromEntries(Object.entries(own.values).filter(([, value]) => value !== ''))
  return { ...own, values, lists: Object.fromEntries(lists.filter(([, rows]) => !Array.isArray(rows) || rows.length)) }
}
