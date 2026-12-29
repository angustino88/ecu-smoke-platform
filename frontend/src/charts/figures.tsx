import type { Verdict } from '../api'
import { inOrder, LABEL, percent, StateIcon, TONE } from '../ui'
import { useWidth } from './index'

/** The way of a number over the last runs, without an axis: the tile beside it has the number */
export function Spark({ values, label }: { values: number[]; label: string }) {
  const [ref, width] = useWidth()
  const height = 34, space = 4
  const low = Math.min(...values), high = Math.max(...values)
  const x = (index: number) => space + (index / Math.max(1, values.length - 1)) * (width - 2 * space)
  const y = (value: number) => (high === low ? height / 2 : space + ((high - value) / (high - low)) * (height - 2 * space))
  if (values.length < 2) return <div ref={ref} className="spark" />
  const line = values.map((v, index) => `${index ? 'L' : 'M'}${x(index)} ${y(v)}`).join('')
  return <div ref={ref} className="spark">{width > 0 && <svg height={height} role="img" aria-label={label}>
    <path className="under" d={`${line}V${height}H${x(0)}z`} /><path className="way" d={line} />
    <circle cx={x(values.length - 1)} cy={y(values.at(-1)!)} r={4} />
  </svg>}</div>
}

export interface Part { key: string; name: string; count: number; tone: 'good' | 'bad' | 'warn' | 'busy' | 'none'; icon?: React.ReactNode }

/** One whole and its parts. The legend has every number, or with `bare` the text beside the bar. */
export function PartsBar({ parts, label, bare }: { parts: Part[]; label: string; bare?: boolean }) {
  const real = parts.filter((p) => p.count)
  const total = real.reduce((sum, p) => sum + p.count, 0)
  if (!total) return null
  const text = (p: Part) => `${p.count} ${p.name.toLowerCase()}, ${percent(p.count / total)}`
  return <div className="parts">
    <div className="parts-bar" role="img" aria-label={`${label}: ${real.map(text).join('; ')}`}>
      {real.map((p) => <span key={p.key} className={p.tone} title={text(p)} style={{ flexGrow: p.count }} />)}
    </div>
    {!bare && <p className="legend">{real.map((p) => <span key={p.key}>{p.icon ?? <i className={p.tone} />}<b className="num">{p.count}</b>{p.name.toLowerCase()}</span>)}</p>}
  </div>
}

export const VerdictBar = ({ counts, label = 'Tests' }: { counts: Partial<Record<Verdict, number>>; label?: string }) => (
  <PartsBar label={label} parts={inOrder(counts).map(([v, count]) => ({ key: v, name: LABEL[v], count, tone: TONE[v], icon: <StateIcon state={v} quiet /> }))} />
)
