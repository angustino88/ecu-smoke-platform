import { CalendarClock, Play, Plus, Workflow } from 'lucide-react'
import { useState } from 'react'
import { call, type Pipeline, type Schedule } from '../api'
import { Cells } from '../charts/marks'
import { useApp, useBenches, useCanEdit, usePipelines, useReload } from '../data'
import { go, inProject, runPath } from '../router'
import { Badge, Dialog, Empty, Failure, Field, Loading, Page, Panel, Table, Time, useAction } from '../ui'
import { DAYS, words } from './logic'
import { StartRun } from './StartRun'
import { stateOf } from './RunsPage'

export function PipelinesPage() {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const pipelines = usePipelines(project)
  const [starting, setStarting] = useState<number | null>(null)
  const [timing, setTiming] = useState<{ pipeline: number; schedule?: Schedule } | null>(null)
  const list = pipelines.data
  const create = canEdit && <a className="button main" href={inProject(project, 'pipelines', 'new')}><Plus />New pipeline</a>
  return <Page title="Pipelines" about="What happens in which order, and when it starts by itself" actions={create}>
    <Failure error={pipelines.error} />
    <Panel flush>
      {!list ? !pipelines.error && <Loading /> : !list.length ? <Empty icon={<Workflow />} title="No pipeline yet" action={create}>A pipeline says what happens in which order: flash, smoke tests, all tests, switch off.</Empty>
        : <Table label="Pipelines" rows={list} rowKey={(p) => p.id} href={(p) => inProject(project, 'pipelines', p.id)} columns={[
          { key: 'name', title: 'Pipeline', kind: 'wide', sort: (p) => p.name, cell: (p) => <><a className="name" href={inProject(project, 'pipelines', p.id)}>{p.name}</a>{p.content.description && <small>{p.content.description}</small>}</> },
          { key: 'stages', title: 'Stages', kind: 'wide', cell: (p) => <ol className="flow">{p.content.stages.map((s) => <li key={s.name} className={s.when ? 'when' : ''} title={s.when === 'always' ? 'Runs always' : s.when ? 'Runs only after a failure' : undefined}>{s.name}</li>)}</ol> },
          { key: 'last', title: 'Last runs', kind: 'tight', cell: (p) => (p.last_run ? <span className="row" style={{ flexWrap: 'nowrap' }}><a href={runPath(p.last_run.id)}><Badge state={stateOf(p.last_run)} /></a><Cells label={`Last runs of ${p.name}`} onOpen={(key) => void go(runPath(Number(key)))} cells={p.recent.map((r) => ({ key: String(r.id), state: stateOf(r), title: `Run ${r.id}` }))} /></span> : <span className="soft">Never</span>) },
          { key: 'time', title: 'Starts by itself', kind: 'tight', cell: (p) => <>
            {p.schedules.map((s) => <Schedules key={s.id} schedule={s} onChange={canEdit ? () => setTiming({ pipeline: p.id, schedule: s }) : undefined} />)}
            {canEdit && <button className="button quiet small" onClick={() => setTiming({ pipeline: p.id })}><CalendarClock />Add a time</button>}
          </> },
          { key: 'run', title: '', kind: 'number', cell: (p) => canEdit && <button className="button small" onClick={() => setStarting(p.id)}><Play />Run</button> },
        ]} />}
    </Panel>
    {starting !== null && <StartRun pipeline={starting} onClose={() => setStarting(null)} />}
    {timing && <ScheduleDialog {...timing} pipelines={list!} onClose={() => setTiming(null)} />}
  </Page>
}

function Schedules({ schedule, onChange }: { schedule: Schedule; onChange?: () => void }) {
  const text = schedule.kind === 'build' ? 'With each new build' : words(schedule.cron)
  return <div>
    {onChange ? <button className="button quiet small" onClick={onChange}>{text}</button> : text}
    {!schedule.enabled && <small>Switched off</small>}
    {schedule.enabled && schedule.next_at && <small>Next: <Time at={schedule.next_at} /></small>}
    {schedule.problem && <small style={{ color: 'var(--bad)', whiteSpace: 'normal' }}>Did not start: {schedule.problem}</small>}
  </div>
}

function ScheduleDialog({ pipeline, schedule, pipelines, onClose }: { pipeline: number; schedule?: Schedule; pipelines: Pipeline[]; onClose: () => void }) {
  const benches = useBenches().data ?? []
  const simple = /^(\d+) (\d+) \* \* (\*|1-5|[0-6])$/.exec(schedule?.cron ?? '0 22 * * 1-5')
  const [kind, setKind] = useState(schedule?.kind ?? 'time')
  const [own, setOwn] = useState(!simple && kind === 'time')
  const [time, setTime] = useState(simple ? `${simple[2]!.padStart(2, '0')}:${simple[1]!.padStart(2, '0')}` : '22:00')
  const [day, setDay] = useState(simple?.[3] ?? '1-5')
  const [cron, setCron] = useState(schedule?.cron ?? '')
  const [timezone, setTimezone] = useState(schedule?.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone)
  const [bench, setBench] = useState(schedule?.bench ?? '')
  const [enabled, setEnabled] = useState(schedule?.enabled ?? true)
  const reload = useReload()
  const { busy, error, act } = useAction()
  const done = async () => { await reload('pipelines'); onClose() }
  const save = () => act(async () => {
    const [hour, minute] = time.split(':').map(Number)
    const body = { kind, timezone, bench: bench || null, enabled, variables: schedule?.variables ?? {}, cron: kind === 'build' ? '' : own ? cron : `${minute} ${hour} * * ${day}` }
    await (schedule ? call('PUT', `/schedules/${schedule.id}`, body) : call('POST', `/pipelines/${pipeline}/schedules`, body))
    await done()
  })
  return <Dialog title={`When does ${pipelines.find((p) => p.id === pipeline)?.name} start?`} onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); void save() }}>
      <Field label="Start"><select value={kind} onChange={(event) => setKind(event.target.value as Schedule['kind'])}><option value="time">At a time</option><option value="build">With each new build</option></select></Field>
      {kind === 'time' && <>
        {own ? <Field label="Time as cron" hint="Minute, hour, day, month, day of the week: 0 */4 * * *"><input required value={cron} onChange={(event) => setCron(event.target.value)} /></Field> : <div className="grid">
          <Field label="Time"><input type="time" required value={time} onChange={(event) => setTime(event.target.value)} /></Field>
          <Field label="Days"><select value={day} onChange={(event) => setDay(event.target.value)}><option value="1-5">Monday to Friday</option><option value="*">Every day</option>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
        </div>}
        <Field label="Time zone"><input list="zones" required value={timezone} onChange={(event) => setTimezone(event.target.value)} /></Field>
        <datalist id="zones">{Intl.supportedValuesOf('timeZone').map((z) => <option key={z} value={z} />)}</datalist>
        <button type="button" className="button quiet small" style={{ justifySelf: 'start' }} onClick={() => { setOwn(!own); setCron(cron || '0 */4 * * *') }}>{own ? 'Choose time and days' : 'Write as cron'}</button>
      </>}
      <Field label="Bench"><select value={bench} onChange={(event) => setBench(event.target.value)}><option value="">The first free one that fits</option>{benches.map((b) => <option key={b.name}>{b.name}</option>)}</select></Field>
      <p className="soft">{kind === 'time' ? 'The newest build is used. ' : ''}A run that still waits is replaced by a newer one.</p>
      <label className="check"><input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />Switched on</label>
      <Failure error={error} />
      <footer>
        {schedule && <button type="button" className="button danger first" disabled={busy} onClick={() => void act(async () => { await call('DELETE', `/schedules/${schedule.id}`); await done() })}>Delete</button>}
        <button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy}>Save</button>
      </footer>
    </form>
  </Dialog>
}
