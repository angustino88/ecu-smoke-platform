import { Ban, CalendarClock, ChevronDown, CircuitBoard, HeartPulse, Unlock, Wrench } from 'lucide-react'
import { useState } from 'react'
import { call, e, type Bench, type Run, type State } from '../api'
import { useApp, useBenches, useCanEdit, useReload } from '../data'
import { go, runPath } from '../router'
import { Badge, Dialog, Empty, Failure, Field, Loading, Menu, Note, Page, Panel, SearchBox, Time, toast, useAction } from '../ui'

export const benchState = (b: Bench): [State, string] =>
  !b.registered ? ['not run', 'No agent'] : !b.online ? ['error', 'Offline'] : b.blocked ? ['error', 'Blocked'] : b.run ? ['running', 'Working'] : ['ready', 'Free']

export function BenchesPage() {
  const { data, error } = useBenches()
  const [search, setSearch] = useState('')
  const shown = data?.filter((b) => `${b.name} ${b.title} ${b.capabilities.join(' ')}`.toLowerCase().includes(search.toLowerCase()))
  return <Page title="Benches" about="Computers with an ECU, its supply and its tools. Each runs one job at a time">
    <Failure error={error} />
    {(data?.length ?? 0) > 6 && <div className="filters"><SearchBox value={search} onChange={setSearch} placeholder="Search name or what it can do" wait={0} /></div>}
    {!data ? !error && <Loading /> : !data.length && <Panel><Empty icon={<CircuitBoard />} title="No bench yet">Benches are files in the folder benches of the assets repository.</Empty></Panel>}
    <div className="benches">{shown?.map((bench) => <BenchCard key={bench.name} bench={bench} />)}</div>
  </Page>
}

function BenchCard({ bench }: { bench: Bench }) {
  const { user } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const { busy, error, act } = useAction()
  const [open, setOpen] = useState<'block' | 'book' | 'agent' | null>(null)
  const change = (method: string, path: string, body?: unknown) => act(async () => { await call(method, `/benches/${e(bench.name)}/${path}`, body); await reload('benches') })
  const [state, text] = benchState(bench)
  const mine = bench.booked_by === user.name || user.role === 'admin'
  return <Panel className="bench" flush title={bench.name} about={bench.title} actions={<Badge state={state}>{text}</Badge>}>
    <div className="inside" style={{ padding: 16 }}>
      {bench.run && <p>Works on <a href={runPath(bench.run.id)}>run {bench.run.id}, {bench.run.title}</a></p>}
      {bench.blocked && <Note tone="warn">{bench.blocked} No run starts here until somebody frees the bench.</Note>}
      {bench.booked_by && <Note>Booked by {bench.booked_by} until <Time at={bench.booked_until} />. Runs of other people wait.</Note>}
      {Object.keys(bench.devices).length > 0 ? <dl className="devices">{Object.entries(bench.devices).map(([name, answer]) => <div key={name}><dt>{name}</dt><dd>{answer}</dd></div>)}</dl> : <p className="soft">{bench.registered ? 'The devices were not checked yet.' : 'No agent works on this bench yet. An administrator sets it up.'}</p>}
      <p className="chips">{bench.simulated && <code>simulated, no hardware</code>}{bench.capabilities.map((c) => <code key={c}>{c.replace(':', ' ')}</code>)}</p>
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
