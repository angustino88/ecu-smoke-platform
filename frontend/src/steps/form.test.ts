import { expect, test } from 'vitest'
import type { StepInfo } from '../api'
import { cell, close, fieldsOf, fromYaml, hexed, open, read, toYaml } from './form'

const infos: StepInfo[] = [
  { name: 'wait', about: '', short: 'time', schema: { properties: { time: { type: 'string', pattern: '(?:ms|s|min|h)', examples: ['500ms'] } }, required: ['time'] } },
  { name: 'power.on', about: '', short: null, schema: { properties: { rails: { anyOf: [{ type: 'array', items: { type: 'string' } }, { type: 'null' }], default: null } } } },
  {
    name: 't32.write', about: '', short: null,
    schema: { properties: { variable: { type: 'string' }, value: { type: 'number' }, restore: { type: 'boolean', default: true } }, required: ['variable', 'value'] },
  },
]

test('steps keep their shortest form', () => {
  for (const step of [{ wait: '1s' }, { 'power.on': null }, { 'power.on': { rails: ['KL30'] } }, { use: 'door.lock' }, { use: { block: 'door.lock', value: 2 } }]) {
    const { name, args } = open(step, infos)
    expect(close(name, args, infos)).toEqual(step)
  }
  expect(open({ use: 'door.lock' }, infos).args).toEqual({ block: 'door.lock' })
})

test('fields', () => {
  expect(fieldsOf('t32.write', {}, infos, {}).map((f) => [f.kind, f.required, f.example])).toEqual([['text', true, ''], ['text', true, ''], ['switch', false, 'true']])
  expect(fieldsOf('power.on', {}, infos, {})[0]?.kind).toBe('list')
  const inputs = fieldsOf('use', { block: 'door.lock' }, infos, { 'door.lock': { value: null, time: '1s' } })
  expect(inputs.map((f) => [f.name, f.required, f.example])).toEqual([['value', true, ''], ['time', false, '1s']])
})

test('numbers are numbers, and placeholders stay a text', () => {
  const number = { kind: 'text', number: true } as const
  expect(['5', '-1.5', '${row.value}', '3 + 1', ''].map((t) => read(t, number))).toEqual([5, -1.5, '${row.value}', '3 + 1', undefined])
  expect(read('22 F1', { kind: 'text', number: false })).toBe('22 F1')
  expect(read('KL30, KL15', { kind: 'list', number: false })).toEqual(['KL30', 'KL15'])
})

test('identifiers are hexadecimal, also after a round trip', () => {
  const steps = [{ 'uds.read': { did: 0xf195, length: 16 } }, { 'uds.dtc': { dtc: 0x9b0111 } }]
  const yaml = toYaml(steps)
  expect(yaml).toContain('did: 0xF195\n')
  expect(yaml).toContain('dtc: 0x9B0111')
  expect(yaml).toContain('length: 16')
  expect(fromYaml(yaml)).toEqual(hexed(steps))
  expect(hexed({ allowed_dtcs: [1], session_did: 0x110 })).toEqual({ allowed_dtcs: ['0x01'], session_did: '0x0110' })
})

test('cells', () => {
  expect(['5', '800ms', '0xF190', '[1, 2]', '', 'a: b: c'].map((t) => cell(t))).toEqual([5, '800ms', 61840, [1, 2], undefined, 'a: b: c'])
  expect(cell('0xF190', 'did')).toBe('0xF190')
})
