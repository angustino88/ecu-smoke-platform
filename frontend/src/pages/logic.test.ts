import { expect, test } from 'vitest'
import type { Verdict } from '../api'
import { changes, compare, csv, kinds, runQuery } from './logic'

test('names of build files', () => {
  expect(kinds(['app.ELF', 'boot.hex', 'app.hex', 'cal.s19', 'README', 'x.7z'])).toEqual(['elf', 'hex', 'hex2', 'srec', 'file', 'file2'])
})

test('only changes with the same build are unstable', () => {
  const runs = [1, 2, 3, 4].map((id) => ({ id, build: id < 3 ? 'a' : 'b', verdict: 'passed' as Verdict, at: '' }))
  const of = (...verdicts: Verdict[]) => changes({ key: '', title: '', component: '', verdicts: Object.fromEntries(verdicts.map((v, i) => [i + 1, v])) }, runs)
  expect(of('passed', 'passed', 'failed', 'failed')).toBe(0)
  expect(of('passed', 'failed', 'passed', 'not run')).toBe(1)
})

test('the address of the page becomes a question to the server', () => {
  const ask = (address: string) => runQuery(new URLSearchParams(address), 'demo', 25)
  expect(ask('')).toBe('project=demo&size=25')
  expect(ask('show=failed&q=1.4&page=2')).toBe('project=demo&size=25&q=1.4&page=2&verdict=failed&verdict=error')
  expect(ask('show=going&bench=b1')).toBe('project=demo&size=25&bench=b1&state=running')
})

test('a spreadsheet does not run a text as a formula', () => {
  expect(csv([['a', 1.5, null], ['=1+1', 'say "hi", you', -3]])).toBe('a,1.5,\r\n\'=1+1,"say ""hi"", you",-3')
})

test('what a version has changed', () => {
  const lines = (before: string, after: string) => compare(before, after).map((l) => ({ same: ' ', new: '+', old: '-' })[l.kind] + l.text)
  expect(lines('a\nb\nc\n', 'a\nx\nc\nd\n')).toEqual([' a', '-b', '+x', ' c', '+d'])
  expect(lines('a\n', 'a\n')).toEqual([' a'])
})
