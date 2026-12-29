import {
  Activity, Ban, Bug, Cable, CalendarClock, ChevronDown, CircleCheck, CircuitBoard, Cpu, HeartPulse, Monitor, Server, ToggleRight, Unlock, Unplug, Wrench, Zap, type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { call, e, type Activity as Work, type Bench, type Past, type Run, type State } from '../api'
import { Cells } from '../charts/marks'
import { BenchTimeline } from '../charts/timeline'
import { useActivity, useApp, useBenches, useCanEdit, useReload } from '../data'
import { go, runPath, useQueryState } from '../router'
import { Badge, Choice, Dialog, duration, Empty, Failure, Field, Loading, Menu, Note, Page, Panel, SearchBox, StateIcon, Time, toast, useAction, useNow } from '../ui'
import { whyWaiting } from './live'
import { groupOf, progress, wires, type Group, type Wire } from './logic'

export const benchState = (b: Bench): [State, string] =>
  !b.registered ? ['not run', 'No agent'] : !b.online ? ['error', 'Offline'] : b.blocked ? ['error', 'Blocked'] : b.run ? ['running', 'Working'] : ['ready', 'Free']

export const GROUPS: { key: Group; name: string; about: string; tone: string; icon: LucideIcon }[] = [
  { key: 'free', name: 'Free', about: 'Ready for the next run', tone: 'good', icon: CircleCheck },
  { key: 'busy', name: 'Working', about: 'A run goes on', tone: 'busy', icon: Activity },
  { key: 'blocked', name: 'Blocked', about: 'No run starts there', tone: 'warn', icon: Ban },
  { key: 'away', name: 'Offline', about: 'No contact, or no agent yet', tone: 'none', icon: Unplug },
]

/** Brings the card of a bench into view */
export const showBench = (name: string) => document.getElementById(`bench/${name}`)?.scrollIntoView({ block: 'center' })

export function BenchesPage() {
  const { data, error } = useBenches()
  const [query, setQuery] = useQueryState()
  const [search, setSearch] = useState('')
  const show = query.get('show') ?? '', hours = query.get('hours') ?? '24'
  const activity = useActivity(hours)
  const chosen = query.get('bench') ?? '', loaded = Boolean(data)
  useEffect(() => { if (chosen && loaded) showBench(chosen) }, [chosen, loaded])
  const shown = data?.filter((b) => (!show || groupOf(b) === show) && `${b.name} ${b.title} ${b.capabilities.join(' ')}`.toLowerCase().includes(search.toLowerCase()))
  return <Page title="Benches" about="Computers with an ECU, its supply and its tools. Each runs one job at a time">
    <Failure error={error ?? activity.error} />
    {!data ? !error && <Loading /> : !data.length ? <Panel><Empty icon={<CircuitBoard />} title="No bench yet">Benches are files in the folder benches of the assets repository.</Empty></Panel> : <>
      <div className="tiles" role="group" aria-label="State of the benches">{GROUPS.map(({ key, name, about, tone, icon: Shape }) => {
        const count = data.filter((b) => groupOf(b) === key).length
        return <button key={key} className={`tile status ${count ? tone : 'none'}`} aria-pressed={show === key} onClick={() => setQuery({ show: show === key ? null : key, bench: null })}>
          <span className="disc" aria-hidden><Shape /></span><span>{name}</span><strong>{count}</strong><small>{about}</small>
        </button>
      })}</div>
      <Panel title="What the benches have done" about="Runs of all projects. The number at the right is the time with work" actions={
        <Choice label="Period" value={hours} onChange={(value) => setQuery({ hours: value === '24' ? null : value })} options={[{ key: '24', title: '24 hours' }, { key: '72', title: '3 days' }, { key: '168', title: '7 days' }]} />}>
        {!activity.data ? !activity.error && <Loading rows={3} /> : <div className="stack">
          <BenchTimeline activity={activity.data} names={shown!.map((b) => b.name)} />
          <p className="legend"><span><i className="good" />Passed</span><span><i className="bad" />Failed</span><span><i className="warn" />Error</span><span><i className="busy" />Running</span><span><i className="none" />Canceled</span></p>
          <Waiting activity={activity.data} benches={data} />
        </div>}
      </Panel>
      {data.length > 6 && <div className="filters"><SearchBox value={search} onChange={setSearch} placeholder="Search name or what it can do" wait={0} /></div>}
      {!shown!.length && <Panel><Empty title="No bench fits" action={<button className="button" onClick={() => { setQuery({ show: null }); setSearch('') }}>Show all benches</button>} /></Panel>}
      <div className="benches">{shown!.map((bench) => <BenchCard key={bench.name} bench={bench} chosen={bench.name === chosen} past={activity.data?.benches[bench.name]} />)}</div>
    </>}
  </Page>
}

/** The runs that wait, and why */
function Waiting({ activity, benches }: { activity: Work; benches: Bench[] }) {
  if (!activity.waiting.length) return null
  return <div className="waiting"><h3>{activity.waiting.length} {activity.waiting.length === 1 ? 'run waits' : 'runs wait'}</h3><ul>{activity.waiting.map((r) => <li key={r.id}>
    <StateIcon state="queued" quiet /><span><a href={runPath(r.id)}>Run {r.id}, {r.title}</a> <span className="soft">for {r.bench_wanted ?? 'any bench'}, since <Time at={r.created_at} /></span><small>{whyWaiting({ ...r, kind: 'pipeline' }, benches)}</small></span>
  </li>)}</ul></div>
}

const WIRE: Record<Wire, LucideIcon> = { power: Zap, bus: Cable, debugger: Bug, line: ToggleRight, remote: Server }

/** The bench as a picture: the PC, everything between, and the ECU */
function Wiring({ bench }: { bench: Bench }) {
  const state = !bench.registered || !bench.online ? 'away' : bench.run ? 'working' : 'on'
  return <div className={`wiring ${state}`}>
    <div className="end"><Monitor aria-hidden /><b>PC</b><small>{bench.registered ? (bench.online ? 'Online' : 'Offline') : 'No agent'}</small></div>
    <ul aria-label="Connections to the ECU">{wires(bench.capabilities).map(({ kind, name, items }) => { const Shape = WIRE[kind]; return <li key={kind} className={kind}><span title={items.join(', ')}><Shape aria-hidden /><b>{name}</b>{items.length > 0 && <small>{items.join(', ')}</small>}</span></li> })}</ul>
    <div className="end"><Cpu aria-hidden /><b>ECU</b><small>{bench.simulated ? 'Simulated' : 'Real'}</small></div>
  </div>
}

export function RunProgress({ started, usual }: { started: string; usual: number | null | undefined }) {
  const now = useNow()
  const seconds = Math.max(0, (now - Date.parse(started)) / 1000)
  if (!usual) return <p className="soft">Works for {duration(seconds)}</p>
  const { share, text } = progress(started, usual, now)
  return <div className="going"><progress max={1} value={share} aria-label="Time of the run" /><p><span className="num">{duration(seconds)}</span><span>{text}</span></p></div>
}

function BenchCard({ bench, chosen, past }: { bench: Bench; chosen: boolean; past?: Past[] }) {
  const { user } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const { busy, error, act } = useAction()
  const [open, setOpen] = useState<'block' | 'book' | 'agent' | null>(null)
  const change = (method: string, path: string, body?: unknown) => act(async () => { await call(method, `/benches/${e(bench.name)}/${path}`, body); await reload('benches') })
  const [state, text] = benchState(bench)
  const mine = bench.booked_by === user.name || user.role === 'admin'
  return <Panel id={`bench/${bench.name}`} className={`bench ${chosen ? 'chosen' : ''}`} flush title={bench.name} about={bench.title} actions={<Badge state={state}>{text}</Badge>}>
    <div className="inside" style={{ padding: 16 }}>
      <Wiring bench={bench} />
      {bench.run && <div><p>Works on <a href={runPath(bench.run.id)}>run {bench.run.id}, {bench.run.title}</a></p><RunProgress started={bench.run.started_at} usual={bench.run.usual} /></div>}
      {bench.blocked && <Note tone="warn">{bench.blocked} No run starts here until somebody frees the bench.</Note>}
      {bench.booked_by && <Note>Booked by {bench.booked_by} until <Time at={bench.booked_until} />. Runs of other people wait.</Note>}
      {Object.keys(bench.devices).length > 0 ? <dl className="devices">{Object.entries(bench.devices).map(([name, answer]) => <div key={name}><dt>{name}</dt><dd>{answer}</dd></div>)}</dl> : <p className="soft">{bench.registered ? 'The devices were not checked yet.' : 'No agent works on this bench yet. An administrator sets it up.'}</p>}
      {past && past.length > 0 && <div className="row spread"><span className="soft">Last runs</span><Cells label={`Last runs of ${bench.name}`} onOpen={(key) => void go(runPath(Number(key)))} cells={past.slice(-24).map((r) => ({ key: String(r.id), state: r.state === 'finished' ? r.verdict ?? 'error' : r.state, title: `Run ${r.id}, ${r.title}`, about: <Time at={r.started_at} /> }))} /></div>}
      {bench.registered && <small>{[bench.info.system, bench.info.agent && `agent ${bench.info.agent}`].filter(Boolean).join(', ')}{bench.checked_at && <>, checked <Time at={bench.checked_at} /></>}{!bench.online && bench.last_seen && <>, last contact <Time at={bench.last_seen} /></>}</small>}
      <Failure error={error} />
    </div>
    {canEdit && <div className="foot">
      <button className="button small" disabled={busy || !bench.online} onClick={() => void act(async () => { const run = await call<Run>('POST', '/runs', { kind: 'check', bench: bench.name }); void go(runPath(run.id)) })}><HeartPulse />Check devices</button>
      {bench.blocked && <button className="button small" disabled={busy} onClick={() => void change('PUT', 'block', { reason: '' })}><Unlock />Free the bench</button>}
      <Menu align="start" trigger={<button className="button small" disabled={busy}>More<ChevronDown /></button>} items={[
        bench.booked_by ? mine && { name: 'End the booking', icon: <CalendarClock />, onSelect: () => void change('DELETE', 'booking') } : { name: 'Book', about: 'Only your runs start here for some hours', icon: <CalendarClock />, onSelect: () => setOpen('book') },
        !bench.blocked && { name: 'Block', about: 'No run starts here, for example during a repair', icon: <Ban />, onSelect: () => setOpen('block') },
        user.role === 'admin' && { name: 'Set up the agent', icon: <Wrench />, onSelect: () => setOpen('agent') },
      ]} />
    </div>}
    {open === 'agent' && <AgentDialog bench={bench} onClose={() => setOpen(null)} />}
    {open === 'block' && <BlockDialog name={bench.name} onClose={() => setOpen(null)} onSave={(reason) => { setOpen(null); void change('PUT', 'block', { reason }) }} />}
    {open === 'book' && <BookDialog name={bench.name} onClose={() => setOpen(null)} onSave={(hours) => { setOpen(null); void change('POST', 'booking', { hours }) }} />}
  </Panel>
}

function BlockDialog({ name, onSave, onClose }: { name: string; onSave: (reason: string) => void; onClose: () => void }) {
  const [reason, setReason] = useState('')
  return <Dialog title={`Block ${name}`} onClose={onClose}><form onSubmit={(event) => { event.preventDefault(); onSave(reason) }}>
    <Field label="Reason" hint="Runs wait until the bench is free again. A run that goes on is not stopped."><input autoFocus required maxLength={300} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
    <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main">Block</button></footer>
  </form></Dialog>
}

function BookDialog({ name, onSave, onClose }: { name: string; onSave: (hours: number) => void; onClose: () => void }) {
  const [hours, setHours] = useState(2)
  return <Dialog title={`Book ${name}`} onClose={onClose}><form onSubmit={(event) => { event.preventDefault(); onSave(hours) }}>
    <Field label="Hours" hint="Only your own runs start on this bench during this time."><input type="number" autoFocus min={1} max={72} value={hours} onChange={(event) => setHours(Number(event.target.value))} /></Field>
    <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main">Book</button></footer>
  </form></Dialog>
}

function AgentDialog({ bench, onClose }: { bench: Bench; onClose: () => void }) {
  const [token, setToken] = useState('')
  const { busy, error, act } = useAction()
  const command = `.\\ecu-smoke-agent register --server ${location.origin} --token ${token}`
  return <Dialog title={`Agent of ${bench.name}`} onClose={onClose} wide>
    {!token ? <>
      <p>The agent is a program on the bench PC. It asks this server for runs, so the PC needs no open port.</p>
      {bench.registered && <p className="note warn">This bench already has an agent. The old agent loses its access when the new one registers.</p>}
      <Failure error={error} />
      <footer><button className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy} onClick={() => void act(async () => setToken((await call<{ token: string }>('POST', `/benches/${e(bench.name)}/token`)).token))}>Make a token</button></footer>
    </> : <>
      <p>Run this on the bench PC, in the folder <code>ecu-smoke-platform</code>, after <code>python setup_venv.py</code>. The token works once, for one hour, and is not shown again.</p>
      <pre className="command">{command}</pre>
      <p>Then start the agent: <code>.\ecu-smoke-agent run</code></p>
      <footer><button className="button" onClick={() => void navigator.clipboard?.writeText(command).then(() => toast('Copied'))}>Copy</button><button className="button main" onClick={onClose}>Done</button></footer>
    </>}
  </Dialog>
}
