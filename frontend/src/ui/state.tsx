import { Ban, Check, CircleDashed, CircleSlash, Clock, LoaderCircle, Minus, TriangleAlert, X, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import type { State, Verdict } from '../api'

const ICONS: Record<State, LucideIcon> = {
  passed: Check, ready: Check, failed: X, invalid: X, error: TriangleAlert, canceled: Ban, 'not set up': CircleDashed,
  skipped: CircleSlash, 'not run': Minus, queued: Clock, running: LoaderCircle,
}

export const LABEL: Record<State, string> = {
  passed: 'Passed', ready: 'Ready', failed: 'Failed', invalid: 'Mistake', error: 'Error', canceled: 'Canceled',
  'not set up': 'Not set up', skipped: 'Switched off', 'not run': 'Not run', queued: 'Waiting', running: 'Running',
}

/** Four groups are enough for the eye. The shape of the icon tells the rest. */
export const TONE: Record<State, 'good' | 'bad' | 'warn' | 'busy' | 'none'> = {
  passed: 'good', ready: 'good', failed: 'bad', invalid: 'bad', error: 'warn', canceled: 'none',
  'not set up': 'none', skipped: 'none', 'not run': 'none', queued: 'none', running: 'busy',
}

/** Shape and color, so that nobody has to tell the colors apart */
export function StateIcon({ state, quiet }: { state: State; quiet?: boolean }) {
  const Shape = ICONS[state]
  return <span className={`state ${TONE[state]} ${state === 'running' ? 'turning' : ''}`} role={quiet ? undefined : 'img'} aria-hidden={quiet} aria-label={quiet ? undefined : LABEL[state]}><Shape /></span>
}

export const Badge = ({ state, children }: { state: State; children?: ReactNode }) => (
  <span className={`badge ${TONE[state]}`}><StateIcon state={state} quiet />{children ?? LABEL[state]}</span>
)

/** For everything that is not the state of a run or a test */
export const Tag = ({ tone = 'none', children }: { tone?: 'good' | 'bad' | 'warn' | 'busy' | 'none'; children: ReactNode }) => (
  <span className={`badge ${tone}`}>{children}</span>
)

const ORDER: Verdict[] = ['failed', 'error', 'passed', 'canceled', 'not run', 'not set up', 'skipped']
type Numbers = Partial<Record<Verdict, number>>
export const inOrder = (counts: Numbers) => ORDER.filter((v) => counts[v]).map((v) => [v, counts[v]!] as const)

/** All tests of a run as one bar. The numbers beside it say the same, so nobody needs the colors. */
export function CountBar({ counts, large }: { counts: Numbers; large?: boolean }) {
  const parts = inOrder(counts)
  if (!parts.length) return null
  const text = parts.map(([v, n]) => `${n} ${LABEL[v].toLowerCase()}`).join(', ')
  return <span className={`count-bar ${large ? 'large' : ''}`} role="img" aria-label={text} title={text}>
    {parts.map(([v, n]) => <i key={v} className={TONE[v]} style={{ flexGrow: n }} />)}
  </span>
}
