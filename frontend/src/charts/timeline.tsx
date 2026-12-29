import type { Activity, Past, State } from '../api'
import { go, runPath } from '../router'
import { duration, LABEL, percent, StateIcon, Time, TONE } from '../ui'
import { useWidth } from './index'
import { FloatTip, useMarks } from './marks'
import { busy, clock, hours, ticks } from './scale'

const stateOf = (run: Past) => (run.state === 'finished' ? run.verdict ?? 'error' : run.state)
export const secondsOfPast = (run: Past, until: number) => ((run.finished_at ? Date.parse(run.finished_at) : until) - Date.parse(run.started_at)) / 1000

/** One row for each bench, one block for each run: who is busy, who has nothing to do, and where runs fail */
export function BenchTimeline({ activity, names }: { activity: Activity; names: string[] }) {
  const [ref, width] = useWidth()
  const from = Date.parse(activity.since), until = Date.parse(activity.until)
  const place = (time: number) => ((time - from) / (until - from)) * 100
  const marks = hours(from, until, Math.max(2, Math.floor((width - 190) / 78)))
  return <div className="timeline" ref={ref}>
    {names.map((name) => <Row key={name} name={name} runs={activity.benches[name] ?? []} {...{ from, until, place }} marks={marks.map((m) => place(m))} />)}
    <div className="axis" aria-hidden><span /><div>{marks.map((m) => place(m) < (width < 500 ? 70 : 95) && <small key={m} style={{ left: `${place(m)}%` }}>{clock(m, until - from)}</small>)}<small className="end" style={{ left: '100%' }}>Now</small></div><span /></div>
  </div>
}

function Row({ name, runs, from, until, place, marks }: { name: string; runs: Past[]; from: number; until: number; place: (time: number) => number; marks: number[] }) {
  const { chosen, control } = useMarks(runs.length, (index) => void go(runPath(runs[index]!.id)))
  const run = chosen && runs[chosen.index]
  const share = busy(runs, from, until)
  return <div className="bench-row">
    <a className="name" href="/benches">{name}</a>
    <div className="track" aria-label={`${name}: ${runs.length} runs, busy for ${percent(share)} of the time. Arrow keys choose a run, Enter opens it.`} {...control}>
      {marks.map((m) => <u key={m} style={{ left: `${m}%` }} />)}
      {runs.map((r, index) => {
        const start = Math.max(0, place(Date.parse(r.started_at))), end = place(r.finished_at ? Date.parse(r.finished_at) : until)
        return <i key={r.id} data-mark={index} className={`${TONE[stateOf(r)]} ${r.state === 'running' ? 'now' : ''} ${chosen?.index === index ? 'on' : ''}`} style={{ left: `min(${start}%, calc(100% - 3px))`, width: `${Math.max(0, end - start)}%` }} />
      })}
    </div>
    <span className="num soft">{share && share < 0.01 ? '< 1 %' : `${Math.round(share * 100)} %`}</span>
    {chosen && run && <FloatTip box={chosen.box}>
      <b>Run {run.id}, {run.title}</b><small>{run.build || 'Without a build'}, <Time at={run.started_at} /></small>
      <div><StateIcon state={stateOf(run)} quiet />{LABEL[stateOf(run)]}<span>{duration(secondsOfPast(run, until))}</span></div>
    </FloatTip>}
  </div>
}

export interface Bar { key: string; name: string; title: string; state: State; start: number; seconds: number }

/** When each test has run and how long, so that the slow ones are easy to see */
export function Waterfall({ groups, end, onOpen }: { groups: { name: string; bars: Bar[] }[]; end: number; onOpen: (key: string) => void }) {
  const [ref, width] = useWidth()
  const place = (seconds: number) => Math.min(100, (seconds / Math.max(end, 0.001)) * 100)
  const marks = ticks(0, end, width < 500 ? 2 : 5)
  const step = { backgroundSize: `${place(marks[1] ?? end)}% 100%` }
  return <div className="waterfall" ref={ref}>
    <div className="axis" aria-hidden><span /><span /><div>{marks.map((m) => place(m) < 96 && <small key={m} style={{ left: `${place(m)}%` }}>{m ? duration(m) : '0'}</small>)}</div><span /></div>
    {groups.map((g) => <section key={g.name} aria-label={g.name}>
    <h3>{g.name}<span className="num">{duration(g.bars.reduce((sum, b) => sum + b.seconds, 0))}</span></h3>
    {g.bars.map((b) => <button key={b.key} onClick={() => onOpen(b.key)} title={b.title}>
      <StateIcon state={b.state} /><code>{b.name}</code>
      <span className="track" style={step} aria-hidden><i className={TONE[b.state]} style={{ left: `${place(b.start)}%`, width: `${place(b.seconds)}%` }} /></span>
      <span className="num">{duration(b.seconds)}</span>
    </button>)}
  </section>)}
  </div>
}
