import { CalendarClock, CircuitBoard, Clock } from 'lucide-react'
import type { Activity, Bench, Past } from '../api'
import { useActivity, useApp, useBenches } from '../data'
import { GROUPS, RunProgress, showBench } from '../pages/BenchesPage'
import { whyWaiting } from '../pages/live'
import { benchLine, groupOf, mostActive, progress } from '../pages/logic'
import { benchPath, runPath } from '../router'
import { Time, Tip, TONE, useNow } from '../ui'

const MOST = 6
const stateOf = (r: Past) => (r.state === 'finished' ? r.verdict ?? 'error' : r.state)

/** The state of the benches is always in view, because everything waits for them */
export function Lab({ here }: { here: boolean }) {
  const benches = useBenches().data ?? []
  const activity = useActivity('24').data
  const now = useNow()
  const free = benches.filter((b) => groupOf(b) === 'free').length
  const shown = mostActive(benches, MOST), more = benches.length - shown.length, waiting = activity?.waiting ?? []
  return <nav className="lab" aria-label="Benches">
    <Tip side="right" text={`Benches, ${free} of ${benches.length} free`}><a href="/benches" aria-current={here ? 'page' : undefined}><CircuitBoard aria-hidden /><span className="word">Benches</span>{benches.length > 0 && <small className="word">{free} of {benches.length} free</small>}</a></Tip>
    {shown.map((b) => <Line key={b.name} bench={b} now={now} activity={activity} />)}
    {more > 0 && <a className="rest" href="/benches"><span aria-hidden>+{more}</span><span className="word">more {more === 1 ? 'bench' : 'benches'}</span></a>}
    {waiting.length > 0 && <Tip side="right" card text={<><b>These runs wait</b>{waiting.slice(0, 5).map((r) => <p key={r.id}>Run {r.id}, {r.title}<small>{whyWaiting({ ...r, kind: 'pipeline' }, benches)}</small></p>)}</>}>
      <a className="rest waits" href="/benches"><Clock aria-hidden /><span>{waiting.length}<span className="word"> {waiting.length === 1 ? 'run waits' : 'runs wait'}</span></span></a>
    </Tip>}
  </nav>
}

function Line({ bench, now, activity }: { bench: Bench; now: number; activity?: Activity }) {
  const { user } = useApp()
  const { group, short, text } = benchLine(bench, now, user.name)
  const past = activity?.benches[bench.name] ?? []
  const open = group === 'busy' && bench.run
  return <Tip side="right" card text={<About bench={bench} text={text} past={past} waiting={activity?.waiting.filter((r) => r.bench_wanted === bench.name).length ?? 0} />}>
    <a className={`bench-line ${group}`} href={open ? runPath(open.id) : benchPath(bench.name)} onClick={() => { if (!open) showBench(bench.name) }}>
      <Mark bench={bench} now={now} taken={Boolean(bench.booked_by && bench.booked_by !== user.name)} />
      <span className="word">{bench.name}<small className="long">{text}</small></span>
      <small className="short word">{short}</small>
      <span className="cells-strip" aria-hidden>{past.slice(-5).map((r) => <i key={r.id} className={TONE[stateOf(r)]} />)}</span>
    </a>
  </Tip>
}

/** Its shape says the state too. For a run it is a ring that fills up. */
function Mark({ bench, now, taken }: { bench: Bench; now: number; taken: boolean }) {
  const { tone, icon: Shape } = GROUPS.find((g) => g.key === groupOf(bench))!
  if (taken && tone === 'good') return <i className="mark" aria-hidden><CalendarClock /></i>
  if (tone !== 'busy' || !bench.run) return <i className={`mark ${tone}`} aria-hidden><Shape /></i>
  const share = bench.run.usual ? progress(bench.run.started_at, bench.run.usual, now).share : null
  return <i className="mark busy" aria-hidden><svg className={share === null ? 'ring turns' : 'ring'} viewBox="0 0 22 22"><circle cx="11" cy="11" r="8.5" /><circle cx="11" cy="11" r="8.5" pathLength="100" strokeDasharray={`${(share ?? 0.25) * 100} 100`} /></svg></i>
}

function About({ bench, text, past, waiting }: { bench: Bench; text: string; past: Past[]; waiting: number }) {
  const ended = past.filter((r) => r.state === 'finished'), passed = ended.filter((r) => r.verdict === 'passed').length
  return <>
    <b>{bench.name}</b><small>{bench.title}</small>
    {bench.run && bench.online ? <div>Run {bench.run.id}, {bench.run.title}<RunProgress started={bench.run.started_at} usual={bench.run.usual} /></div> : text !== bench.blocked && <p>{text}</p>}
    {bench.blocked && <p>Blocked: {bench.blocked}</p>}
    {bench.booked_by && <p>Booked until <Time at={bench.booked_until} /></p>}
    {waiting > 0 && <p>{waiting === 1 ? '1 run waits' : `${waiting} runs wait`} for it</p>}
    <p className="soft">{ended.length ? `Last 24 hours: ${passed} of ${ended.length} runs passed` : 'No run ended in the last 24 hours'}</p>
  </>
}
