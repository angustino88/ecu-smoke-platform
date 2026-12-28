import { expect, test } from 'vitest'
import { columnsOf, paste } from './table'
import { words } from './logic'

test('cells from Excel fill the table and add rows', () => {
  const rows = [{ name: 'A', dtc: '0x01' }, { name: 'B', time: '1s' }]
  const columns = columnsOf(rows)
  expect(columns).toEqual(['name', 'dtc', 'time'])
  expect(paste(rows, columns, '0x9A0113\t100ms\r\n0x9A0114\t5\textra\r\n', 1, 1)).toEqual([
    { name: 'A', dtc: '0x01' }, { name: 'B', dtc: '0x9A0113', time: '100ms' }, { dtc: '0x9A0114', time: 5 },
  ])
})

test('times in words', () => {
  expect([words('0 22 * * 1-5'), words('5 6 * * 0'), words('0 */4 * * *')]).toEqual(['22:00, Monday to Friday', '06:05, Sunday', '0 */4 * * *'])
})
