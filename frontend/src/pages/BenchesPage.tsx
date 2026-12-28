import { useState } from 'react'
import { call, e, type Bench, type Run } from '../api'
import { useApp, useBenches, useCanEdit, useReload } from '../data'
import { go, link } from '../router'
import { Dialog, Empty, Failure, Field, Icon, Page, Time, useAction } from '../ui'

export function BenchesPage() {
  const { data, error } = useBenches()
  return <Page title="Benches">
    <Failure error={error} />
    {data && !data.length && <Empty>Benches are files in the folder benches of the assets repository.</Empty>}
    <div className="benches">{data?.map((bench) => <BenchCard key={bench.name} bench={bench} />)}</div>
  </Page>
}

function BenchCard({ bench }: { bench: Bench }) {
  const { user } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const { busy, error, act } = useAction()
  const [open, setOpen] = useState<'block' | 'book' | 'agent' | null>(null)
  const change = (method: string, path: string, body?: unknown) => act(async () => { await call(method, `/benches/${e(bench.name)}/${path}`, body); await reload('benches') })
  const state = !bench.registered ? ['not-run', 'No agent'] : !bench.online ? ['error', 'Offline'] : bench.blocked ? ['error', 'Blocked'] : bench.run ? ['running', 'Running'] : ['passed', 'Free']
  return <article className="bench">
    <header><h2>{bench.name}</h2><span className={`badge ${state[0]}`}>{state[1]}</span></header>
    <p>{bench.title}{bench.simulated && ' (simulated, no hardware)'}</p>
    {bench.run && <p><a href={link('runs', bench.run.id)}>Run {bench.run.id}, {bench.run.title}</a></p>}
    {bench.blocked && <p className="failure">{bench.blocked}{bench.blocked && ' No run starts here until somebody frees the bench.'}</p>}
    {bench.booked_by && <p className="warning">Booked by {bench.booked_by} until <Time at={bench.booked_until} />. Runs of other people wait.</p>}
    <dl className="devices">
      {Object.entries(bench.devices).map(([name, answer]) => <div key={name}><dt>{name}</dt><dd>{answer}</dd></div>)}
      {bench.checked_at && <div><dt>Checked</dt><dd><Time at={bench.checked_at} /></dd></div>}
    </dl>
    <p className="tags">{bench.capabilities.map((c) => <code key={c}>{c.replace(':', ' ')}</code>)}</p>
    {bench.registered && <small>{bench.info.system}{bench.info.agent && `, agent ${bench.info.agent}`}{!bench.online && bench.last_seen && <>, last contact <Time at={bench.last_seen} /></>}</small>}
    <Failure error={error} />
    {canEdit && <footer>
      <button disabled={busy || !bench.online} onClick={() => void act(async () => { const run = await call<Run>('POST', '/runs', { kind: 'check', bench: bench.name }); go('runs', run.id) })}>Check devices</button>
      {bench.booked_by ? (bench.booked_by === user.name || user.role === 'admin') && <button disabled={busy} onClick={() => void change('DELETE', 'booking')}>End booking</button> : <button onClick={() => setOpen('book')}>Book</button>}
      {bench.blocked ? <button disabled={busy} onClick={() => void change('PUT', 'block', { reason: '' })}><Icon state="passed" />Free the bench</button> : <button onClick={() => setOpen('block')}>Block</button>}
      {user.role === 'admin' && <button onClick={() => setOpen('agent')}>Set up agent</button>}
    </footer>}
    {open === 'agent' && <AgentDialog bench={bench} onClose={() => setOpen(null)} />}
    {open === 'block' && <BlockDialog name={bench.name} onClose={() => setOpen(null)} onSave={(reason) => { setOpen(null); void change('PUT', 'block', { reason }) }} />}
    {open === 'book' && <BookDialog name={bench.name} onClose={() => setOpen(null)} onSave={(hours) => { setOpen(null); void change('POST', 'booking', { hours }) }} />}
  </article>
}

function BlockDialog({ name, onSave, onClose }: { name: string; onSave: (reason: string) => void; onClose: () => void }) {
  const [reason, setReason] = useState('')
  return <Dialog title={`Block ${name}`} onClose={onClose}><form onSubmit={(event) => { event.preventDefault(); onSave(reason) }}>
    <Field label="Reason" hint="Runs wait until the bench is free again. A run that goes on is not stopped."><input autoFocus required maxLength={300} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
    <footer><button type="button" onClick={onClose}>Cancel</button><button className="main">Block</button></footer>
  </form></Dialog>
}

function BookDialog({ name, onSave, onClose }: { name: string; onSave: (hours: number) => void; onClose: () => void }) {
  const [hours, setHours] = useState(2)
  return <Dialog title={`Book ${name}`} onClose={onClose}><form onSubmit={(event) => { event.preventDefault(); onSave(hours) }}>
    <Field label="Hours" hint="Only your own runs start on this bench during this time."><input type="number" autoFocus min={1} max={72} value={hours} onChange={(event) => setHours(Number(event.target.value))} /></Field>
    <footer><button type="button" onClick={onClose}>Cancel</button><button className="main">Book</button></footer>
  </form></Dialog>
}

function AgentDialog({ bench, onClose }: { bench: Bench; onClose: () => void }) {
  const [token, setToken] = useState('')
  const { busy, error, act } = useAction()
  const command = `ecu-smoke-agent register --server ${location.origin} --token ${token}`
  return <Dialog title={`Agent of ${bench.name}`} onClose={onClose} wide>
    {!token ? <>
      <p>The agent is a program on the bench PC. It asks this server for runs, so the PC needs no open port.</p>
      {bench.registered && <p className="warning">This bench already has an agent. The old agent loses its access when the new one registers.</p>}
      <Failure error={error} />
      <footer><button onClick={onClose}>Cancel</button><button className="main" disabled={busy} onClick={() => void act(async () => setToken((await call<{ token: string }>('POST', `/benches/${e(bench.name)}/token`)).token))}>Make a token</button></footer>
    </> : <>
      <p>Run this on the bench PC. The token works once, for one hour, and is not shown again.</p>
      <pre className="command">{command}</pre>
      <p>Then start the agent: <code>ecu-smoke-agent run</code></p>
      <footer><button onClick={() => void navigator.clipboard?.writeText(command)}>Copy</button><button className="main" onClick={onClose}>Done</button></footer>
    </>}
  </Dialog>
}
