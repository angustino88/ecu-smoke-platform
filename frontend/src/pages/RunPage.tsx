import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { call, e, get, type EventPage, type Question, type Run } from '../api'
import { useBenches, useCanEdit, useReload } from '../data'
import { go, link } from '../router'
import { show } from '../steps/form'
import { Badge, duration, Failure, Icon, Page, size, Time, useAction, useNow } from '../ui'
import { add, EMPTY, first, openQuestions, whyWaiting, type Live, type Part, type StepLine } from './live'
import { Counts, stateOf } from './RunsPage'

/** Asks for new events once a second until the run has ended */
function useLive(id: number) {
  const [live, setLive] = useState<Live>(EMPTY)
  const [page, setPage] = useState<EventPage | null>(null)
  const [error, setError] = useState<unknown>(null)
  useEffect(() => {
    let timer = 0
    let gone = false
    let state = EMPTY
    setLive(EMPTY)
    setPage(null)
    const ask = async () => {
      let wait = 1000
      try {
        const answer = await get<EventPage>(`/runs/${id}/events?after=${state.last}`)
        if (gone) return
        state = add(state, answer.events)
        setLive(state)
        setPage(answer)
        setError(null)
        if (answer.more) wait = 0
        else if (answer.run.state === 'finished') return
      } catch (problem) {
        if (gone) return
        setError(problem)
        wait = 5000
      }
      timer = window.setTimeout(() => void ask(), wait)
    }
    void ask()
    return () => { gone = true; clearTimeout(timer) }
  }, [id])
  return { live, page, error }
}

export function RunPage({ id }: { id: number }) {
  const { live, page, error } = useLive(id)
  const about = useQuery({ queryKey: ['run', id], queryFn: () => get<Run & { stages: string[]; variables: Record<string, unknown> }>(`/runs/${id}`), staleTime: Infinity }).data
  const [chosen, setChosen] = useState<string | null>(null)
  const canEdit = useCanEdit()
  const reload = useReload()
  const { busy, error: problem, act } = useAction()
  const run = page?.run
  const now = useNow(run?.state === 'running')
  useEffect(() => setChosen(null), [id])
  if (!run || !about) return <Failure error={error} />

  const place = chosen ?? first(live)
  const part = live.tests.get(place ?? '') ?? live.stages.find((s) => s.key === place)
  const seconds = run.started_at ? ((run.finished_at ? Date.parse(run.finished_at) : now) - Date.parse(run.started_at)) / 1000 : 0
  return <Page
    title={<>{run.title} <span className="number">Run {run.id}</span></>}
    actions={canEdit && <>
      {run.state !== 'finished' && <button disabled={busy || run.canceled_by !== null} onClick={() => void act(() => call('POST', `/runs/${id}/cancel`))}>{run.canceled_by ? 'Stopping…' : 'Cancel run'}</button>}
      {run.state === 'finished' && <button disabled={busy} title="With the same build, tests and data as in this run" onClick={() => void act(async () => { const next = await call<Run>('POST', `/runs/${id}/again`); await reload('runs'); go('runs', next.id) })}>Run again</button>}
    </>}
  >
    <Failure error={error ?? problem} />
    <div className={`result ${stateOf(run).replaceAll(' ', '-')}`}>
      <Badge state={stateOf(run)} />
      <Counts counts={run.counts} />
      {run.state === 'queued' ? <Waiting run={run} /> : run.reason && <span className="reason">{run.reason}</span>}
    </div>
    <dl className="facts">
      {run.bench && <><dt>Bench</dt><dd>{run.bench}</dd></>}
      {run.build_version && <><dt>Build</dt><dd>{run.build_version}</dd></>}
      <dt>Started by</dt><dd>{run.created_by}, <Time at={run.created_at} /></dd>
      {seconds > 0 && <><dt>Time</dt><dd>{duration(seconds)}</dd></>}
      {run.pipeline_version && <><dt>Pipeline</dt><dd><a href={link('pipelines', run.pipeline_id ?? 0)}>Version {run.pipeline_version}</a></dd></>}
      <dt>Assets</dt><dd><code>{run.assets.slice(0, 8)}</code></dd>
      {Object.entries(about.variables).map(([name, value]) => <span key={name} className="pair"><dt>{name}</dt><dd>{show(value)}</dd></span>)}
      {Object.keys(run.files).length > 0 && <><dt>Files</dt><dd className="files">
        {Object.entries(run.files).sort(([a], [b]) => Number(b === 'report.html') - Number(a === 'report.html')).map(([name, bytes]) => <a key={name} href={`/api/v1/runs/${id}/files/${e(name)}`} target={name.endsWith('.html') ? '_blank' : undefined} rel="noreferrer">{name === 'report.html' ? 'Report' : name} <small>{size(bytes)}</small></a>)}
      </dd></>}
    </dl>
    {openQuestions(page.questions, now).map((q) => <Ask key={q.name} question={q} />)}
    {run.kind === 'check' ? <Devices live={live} /> : <>
      <Stages names={about.stages} live={live} chosen={place} onChoose={setChosen} over={run.state === 'finished'} />
      <div className="split">
        <TestList live={live} chosen={place} onChoose={setChosen} />
        <section className="detail" aria-live="off">
          {part ? <PartView part={part} live={live} now={now} following={chosen === null && run.state === 'running'} /> : run.state === 'running' && <p className="hint">The bench gets ready.</p>}
        </section>
      </div>
    </>}
  </Page>
}

function Waiting({ run }: { run: Run }) {
  const benches = useBenches().data
  return <span className="reason">{benches && whyWaiting(run, benches)}</span>
}

export function Ask({ question, linked }: { question: Question; linked?: boolean }) {
  const canEdit = useCanEdit()
  const reload = useReload()
  const now = useNow()
  const { busy, error, act } = useAction()
  const answer = (yes: boolean) => act(async () => {
    try { await call('POST', `/runs/${question.run}/questions/${e(question.name)}`, { yes }) } finally { await reload('questions') }
  })
  return <div className="ask" role="alertdialog" aria-label="Question of a run">
    <div>
      <strong>{question.message}</strong>
      <small>
        {linked && <><a href={link('runs', question.run)}>Run {question.run}, {question.title}</a> on bench {question.bench}. </>}
        The run waits {duration(Math.max(0, (Date.parse(question.until) - now) / 1000))} more for an answer.
      </small>
      <Failure error={error} />
    </div>
    {canEdit && <><button className="main" disabled={busy} onClick={() => void answer(true)}>Yes</button><button disabled={busy} onClick={() => void answer(false)}>No</button></>}
  </div>
}

function Stages({ names, live, chosen, onChoose, over }: { names: string[]; live: Live; chosen: string | null; onChoose: (key: string) => void; over: boolean }) {
  return <ol className="stages">
    {names.map((name) => {
      const stage = live.stages.find((s) => s.id === name)
      const tests = [...live.tests.values()].filter((t) => t.stage === name)
      const done = tests.filter((t) => t.state !== 'running').length
      const running = stage?.state === 'running'
      return <li key={name}>
        <button className={`stage ${chosen === name || live.tests.get(chosen ?? '')?.stage === name ? 'chosen' : ''}`} disabled={!stage} onClick={() => onChoose(name)}>
          <Icon state={stage?.state ?? (over ? 'not run' : 'queued')} />
          <span><strong>{name}</strong><small>
            {!stage ? (over ? 'Not run' : 'Waits') : running ? (stage.total ? `${done} of ${stage.total} tests` : 'Running') : stage.duration ? duration(stage.duration) : 'Not run'}
            {(stage?.attempts ?? 0) > 1 && `, ${stage!.attempts} tries`}
          </small></span>
          {running && stage.total > 0 && <progress max={stage.total} value={done} aria-label="Tests" />}
        </button>
      </li>
    })}
  </ol>
}

function TestList({ live, chosen, onChoose }: { live: Live; chosen: string | null; onChoose: (key: string) => void }) {
  const [only, setOnly] = useState(false)
  const all = [...live.tests.values()]
  const shown = only ? all.filter((t) => t.state !== 'passed') : all
  if (!all.length) return null
  const groups = Map.groupBy(shown, (t) => t.component)
  return <nav className="tests" aria-label="Tests">
    <label className="check"><input type="checkbox" checked={only} onChange={(event) => setOnly(event.target.checked)} />Hide passed tests</label>
    {[...groups].map(([component, tests]) => <section key={component}>
      <h3>{component}</h3>
      {tests.map((test) => (
        <button key={test.key} className={`test ${test.key === chosen ? 'chosen' : ''}`} aria-current={test.key === chosen} onClick={() => onChoose(test.key)}>
          <Icon state={test.state} /><span><b>{test.id}</b>{test.title}</span>
        </button>
      ))}
    </section>)}
  </nav>
}

const PHASE: Record<string, string> = { setup: 'Before the test', steps: 'Test', teardown: 'After the test' }

function PartView({ part, live, now, following }: { part: Part; live: Live; now: number; following: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { if (following) end.current?.scrollIntoView({ block: 'nearest' }) }, [following, part.steps.length])
  const phases = new Set(part.steps.map((s) => s.phase))
  return <>
    <h2><Icon state={part.state} />{part.id}{part.title !== part.id && <span>{part.title}</span>}</h2>
    {part.reason && <p className={part.state === 'failed' || part.state === 'error' ? 'failure' : 'hint'}>{part.reason}</p>}
    {part.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
    <table className="steps-done">
      <tbody>
        {part.steps.map((step, index) => <StepRow key={index} step={step} heading={phases.size > 1 && step.phase !== part.steps[index - 1]?.phase ? PHASE[step.phase] : undefined} />)}
        {live.now && live.now.place === part.key && <tr className="now">
          <td><Icon state="running" /></td><td colSpan={2}>{live.now.text}</td><td className="right">{duration(Math.max(0, (now - Date.parse(live.now.at)) / 1000))}</td>
        </tr>}
      </tbody>
    </table>
    <div ref={end} />
  </>
}

function StepRow({ step, heading }: { step: StepLine; heading?: string }) {
  return <>
    {heading && <tr className="phase"><th colSpan={4}>{heading}</th></tr>}
    <tr className={step.verdict === '' ? 'group' : step.verdict}>
      <td>{step.verdict && <Icon state={step.verdict} />}</td>
      <td style={{ paddingLeft: step.depth * 20 + 8 }}>{step.text}{step.log?.length > 0 && <details><summary>Output</summary><pre>{step.log.join('\n')}</pre></details>}</td>
      <td>{step.expected && <span className="expected">{step.expected}</span>}{step.detail && <span className="measured">{step.detail}</span>}</td>
      <td className="right" title={`${step.start} s after the start`}>{step.verdict && duration(step.duration)}</td>
    </tr>
  </>
}

const Devices = ({ live }: { live: Live }) => (
  <table><thead><tr><th>Device</th><th>Answer</th></tr></thead><tbody>
    {live.devices.map((d) => <tr key={d.device}><td><Icon state={d.works ? 'passed' : 'error'} /> {d.device}</td><td className="wide">{d.text}</td></tr>)}
  </tbody></table>
)
