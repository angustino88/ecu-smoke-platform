import { expect, test } from 'vitest'
import type { Verdict } from '../api'
import { changes, kinds } from './logic'

test('names of build files', () => {
  expect(kinds(['app.ELF', 'boot.hex', 'app.hex', 'cal.s19', 'README', 'x.7z'])).toEqual(['elf', 'hex', 'hex2', 'srec', 'file', 'file2'])
})

test('only changes with the same build are unstable', () => {
  const runs = [1, 2, 3, 4].map((id) => ({ id, build: id < 3 ? 'a' : 'b', verdict: 'passed' as Verdict, at: '' }))
  const of = (...verdicts: Verdict[]) => changes({ key: '', title: '', component: '', verdicts: Object.fromEntries(verdicts.map((v, i) => [i + 1, v])) }, runs)
  expect(of('passed', 'passed', 'failed', 'failed')).toBe(0)
  expect(of('passed', 'failed', 'passed', 'not run')).toBe(1)
})
