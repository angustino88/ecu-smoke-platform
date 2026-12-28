import { cell } from '../steps/form'

export type Row = Record<string, unknown>

export const columnsOf = (rows: Row[]) => [...new Set(rows.flatMap((row) => Object.keys(row)))]

/** Cells copied from Excel come as lines with tabs. They fill the table from the chosen cell on. */
export function paste(rows: Row[], columns: string[], text: string, atRow: number, atColumn: number): Row[] {
  const next = [...rows]
  text.replace(/\r?\n$/, '').split(/\r?\n/).forEach((line, down) => {
    const row = { ...next[atRow + down] }
    line.split('\t').forEach((value, right) => {
      const column = columns[atColumn + right]
      if (column) row[column] = cell(value, column)
    })
    next[atRow + down] = row
  })
  return next
}
