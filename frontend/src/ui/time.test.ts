import { expect, test } from 'vitest'
import { ago, duration, number, percent } from './time'

test('times without parts that say nothing', () => {
  expect([0.043, 1.24, 24, 121, 1800, 3600, 5400].map(duration)).toEqual(['43 ms', '1.2 s', '24 s', '2 min 1 s', '30 min', '1 h', '1 h 30 min'])
})

test('how long ago', () => {
  const now = new Date(2026, 11, 29, 12, 0).getTime(), before = (minutes: number) => ago(new Date(now - minutes * 60_000).toISOString(), now)
  expect(before(0.2)).toBe('just now')
  expect(before(5)).toBe('5 min ago')
  expect(before(120)).toMatch(/^Today /)
  expect(before(24 * 60)).toMatch(/^Yesterday /)
})

test('numbers', () => {
  expect([0.21, 108.7004, 32.0312, 123456.7].map(number)).toEqual(['0.21', '108.7', '32.03', '123,457'])
  expect([1, 0.9981, 0.5]).toHaveLength(3)
  expect([1, 0.9981, 0.5].map(percent)).toEqual(['100 %', '99.81 %', '50 %'])
})
