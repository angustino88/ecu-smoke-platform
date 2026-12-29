import { expect, test } from 'vitest'
import type { Own, ProjectList } from '../api'
import { change, column, columnsOf, merged, paste, tidy, unfinished } from './table'

const fields = [column('dtc', 'dtc'), column('debounce', 'time')]
const below = [{ name: 'LowVoltage', dtc: 0x9A0001, debounce: '1s' }, { name: 'LampOpen', dtc: 0x9A0113 }]
const own = (lists: Own['lists']): Own => ({ values: {}, lists, skip: {}, adjust: {}, references: {} })

test('a row of the customer keeps what the project does not change', () => {
  let mine = change([], merged(below, undefined)[0]!, 'debounce', '50ms')
  expect(mine).toEqual([{ name: 'LowVoltage', debounce: '50ms' }])
  mine = [...mine, { name: 'Mine', dtc: '0x9A0200' }, {}]
  expect(merged(below, mine).map((r) => [r.name, Boolean(r.below), r.index])).toEqual([['LowVoltage', true, 0], ['LampOpen', true, -1], ['Mine', false, 1], ['', false, 2]])
  expect(change(mine, merged(below, mine)[0]!, 'debounce', undefined)).toEqual(mine.slice(1)) // nothing is left of it
  expect(change(mine, merged(below, mine)[2]!, 'dtc', undefined)[1]).toEqual({ name: 'Mine' })
  expect(change([], merged(below, undefined)[0]!, 'name', 'Other')).toEqual([])
})

test('rows without names count in place of the others', () => {
  expect(merged([{ request: '27 01' }], undefined)).toHaveLength(1)
  expect(merged([{ request: '27 01' }], [{ name: 'Mine' }]).map((r) => r.name)).toEqual(['Mine'])
})

test('cells from Excel fill the table and add rows', () => {
  const rows = [{ name: 'A', dtc: '0x01' }, { name: 'B', note: '1s' }]
  const columns = columnsOf(fields, merged(null, rows))
  expect(columns.map((c) => c.name)).toEqual(['name', 'dtc', 'debounce', 'note'])
  expect(paste(null, rows, columns, '0x9A0113\t100ms\r\n0x9A0114\t5ms\tx\textra\r\n', 1, 1)).toEqual([
    { name: 'A', dtc: '0x01' }, { name: 'B', dtc: '0x9A0113', debounce: '100ms', note: '1s' }, { dtc: '0x9A0114', debounce: '5ms', note: 'x' },
  ])
  expect(paste(below, [], columns, 'LampOpen\t0x9A0200\nNew\t0x9A0300', 1, 0)).toEqual([{ name: 'LampOpen', dtc: '0x9A0200' }, { name: 'New', dtc: '0x9A0300' }])
})

test('a list with a row without a name is not saved in place of the one below', () => {
  const lists = [{ name: 'faults', below } as unknown as ProjectList]
  expect(unfinished(tidy(own({ faults: [{ dtc: '0x01' }] })), lists)).toHaveLength(1)
  expect(tidy(own({ faults: [{}, { name: '' }], bus: { from_bus: 'body', direction: 'sent' } })).lists).toEqual({ bus: { from_bus: 'body', direction: 'sent' } })
})
