import { expect, test } from 'vitest'
import type { Own } from '../api'
import { adjustedBy, below, chosen, decision, decisions, layerName, limitsOf, problemOf, seconds, typed, written } from './layers'

const layers = [{ key: 'platform', name: 'Platform tests', version: '1.2.0', team: 'Base team' }, { key: 'oem-a', name: 'OEM A', version: '1.0.0', team: 'Team OEM A' }]
const any = { type: 'any', min: null, max: null, choices: [], unit: '' }

test('names of the layers', () => {
  expect(['platform', 'oem-a', 'project', 'web', 'default', 'gone'].map((key) => layerName(key, layers))).toEqual(['Platform tests', 'OEM A', 'This project', 'This project', 'Default', 'gone'])
  expect(['web: Slow bench', 'oem-a: Five starts'].map((text) => adjustedBy(text, (key) => layerName(key, layers)).who)).toEqual(['Adjusted for this project', 'Adjusted by OEM A'])
  expect(decision('oem-a: Chapter 4: five starts')).toEqual({ by: 'oem-a', reason: 'Chapter 4: five starts' })
})

test('what counts without the project', () => {
  expect(below({ said: [{ from: 'platform', value: 1 }, { from: 'oem-a', value: 2 }, { from: 'web', value: 3 }], default: 0 })).toEqual({ from: 'oem-a', value: 2 })
  expect(below({ said: [{ from: 'oem-a', value: null }, { from: 'project', value: 3 }], default: 0 })).toEqual({ from: 'default', value: 0 }) // taken away by the customer
  expect(below({ said: [], default: null })).toBeNull()
})

test('one test, one row, or several with a star', () => {
  expect([chosen('COM-*', 'COM-001'), chosen('FM-002[LampOpen]', 'FM-002'), chosen('FM-002', 'FM-0021'), chosen('*-001', 'COM-001'), chosen('COM-*', 'OEMA-COM-001')]).toEqual([true, true, false, true, false])
})

test('typed values keep their type', () => {
  const read = (text: string, type: string) => typed(text, { type, name: 'x' })
  expect([read('1.10', 'text'), read('1.10', 'number'), read('27 01', 'bytes'), read('0xf190', 'did'), read('61840', 'did'), read('0x9A0113', 'dtc')]).toEqual(['1.10', 1.1, '27 01', '0xF190', '0xF190', '0x9A0113'])
  expect([read('0x01, 0x9A0113', 'dtcs'), read(' ', 'text'), read('${start_time}', 'number'), read('{a: 1}', 'group')]).toEqual([['0x01', '0x9A0113'], undefined, '${start_time}', { a: 1 }])
  expect([written(61840, 'did'), written([1, 0x9A0113], 'dtcs'), written(true), written({ a: 1 }), written(null), written([1, 2]), written([])]).toEqual(['0xF190', '0x01, 0x9A0113', 'Yes', '{ a: 1 }', '', '1, 2', 'none'])
})

test('mistakes are seen before saving', () => {
  expect(seconds('300ms * 2 + 1s')).toBeCloseTo(1.6)
  const problem = (value: unknown, more: object) => problemOf(value, { ...any, ...more })
  expect(problem('800', { type: 'time' })).toBe('Write a time with its unit: 500ms')
  expect(problem('9s', { type: 'time', max: 5 })).toBe('At most 5 s')
  expect(problem(-1, { type: 'number', min: 0, unit: 'A' })).toBe('At least 0 A')
  expect(problem('x', { type: 'number' })).toBe('This is not a number')
  expect(problem(1.5, { type: 'count' })).toBe('This is not a whole number')
  expect(problem('27 0', { type: 'bytes' })).toBe('Write bytes: 22 F1 90')
  expect(problem('F190', { type: 'did' })).toBe('Write a number: 0xF190')
  expect(problem('b', { type: 'text', choices: ['a'] })).toBe('Choose one of a')
  expect([problem('${limit}', { type: 'number' }), problem(undefined, { type: 'time' }), problem('22 F1 90', { type: 'bytes' }), problem('800ms', { type: 'time', max: 5 })]).toEqual(['', '', '', ''])
  expect([limitsOf({ ...any, min: 1, max: 100, unit: '%' }), limitsOf({ ...any, type: 'time', max: 2 }), limitsOf(any)]).toEqual(['1 to 100 %', 'At most 2 s', ''])
})

test('decisions of the project in words', () => {
  const own: Own = {
    values: {}, lists: {}, skip: { 'DIAG-010': 'Comes later' }, references: { 'COM-001': ['CB-1', 'CB-2'] },
    adjust: { 'BASE-005': { reason: 'Five starts', level: 'smoke', values: { power_cycles: 5 }, timeout: 300, setup: [{ wait: '1s' }] } },
  }
  expect(decisions(own).map((d) => [d.kind, d.what, d.reason, d.more])).toEqual([
    ['adjust', 'BASE-005', 'Five starts', 'power_cycles = 5, Level smoke, At most 300 s, More steps before the test'], ['references', 'COM-001', 'CB-1, CB-2', ''], ['skip', 'DIAG-010', 'Comes later', ''],
  ])
})
