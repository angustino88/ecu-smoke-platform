import { ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { Evidence, Run, RunTest, State } from '../api'
import { CurveChart, limits } from '../charts'
import { useCanEdit } from '../data'
import { inProject, testPath, useQueryState } from '../router'
import { Badge, Choice, duration, Empty, number, Panel, SearchBox, StateIcon, Table, Tabs, Tag, useKeys } from '../ui'
import { first, isBad, type Live, type Part, type StepLine, type Test } from './live'
import { ReviewBox } from './ReviewBox'
import { TestHistory } from './TestHistory'

type Row = Test & { result?: RunTest }
/** In the address, for a test without an owner */
export const NOBODY = '-'

/** The list of tests on the left, one test on the right. Failures come first. */
export function RunTestsView({ run, live, results, now }: { run: Run; live: Live; results?: RunTest[]; now: number }) {
  const [query, setQuery] = useQueryState()
  const list = useRef<HTMLElement>(null)
  const only = query.get('only') ?? ''
  const team = query.get('team')
  const search = (query.get('q') ?? '').toLowerCase()
  const byKey = new Map(results?.map((r) => [r.key, r]))
  const rows: Row[] = [...live.tests.values()].map((t) => ({ ...t, result: byKey.get(t.id) }))
  const teamOf = (t: Row) => t.result?.owner || t.owner || NOBODY
  const teams = [...new Set(rows.map(teamOf))].toSorted()
  const failed = rows.filter(isBad)
  const found = rows.filter((t) =>
    `${t.id} ${t.title}`.toLowerCase().includes(search) && (!team || teamOf(t) === team) &&
    (!only || (only === 'failed' ? isBad(t) : only === 'open' ? isBad(t) && t.result && !t.result.cause : t.result?.change === only)))
  const stages = new Set(rows.map((t) => t.stage)).size
  const groups = Map.groupBy(found, (t) => (stages > 1 ? `${t.stage}: ${t.component}` : t.component))
  for (const [component, tests] of groups) groups.set(component, tests.toSorted((a, b) => Number(isBad(b)) - Number(isBad(a))))
  const shown = [...groups.values()].flat() // in the order of the list, for the keys
  const wanted = query.get('test')
  const place = wanted && (live.tests.has(wanted) || live.stages.some((s) => s.key === wanted)) ? wanted : (search || only || team ? shown[0]?.key : null) ?? first(live)
  const test = rows.find((t) => t.key === place)
  const part: Part | undefined = test ?? live.stages.find((s) => s.key === place)
  const choose = (key: string | undefined) => { if (key) setQuery({ test: key }) }
  const next = (list: Row[], by: number) => {
    const at = list.findIndex((t) => t.key === place)
    choose(list[at < 0 ? (by > 0 ? 0 : list.length - 1) : (at + by + list.length) % list.length]?.key)
  }
  useKeys({ j: () => next(shown, 1), k: () => next(shown, -1), f: () => next(failed, 1) })
  // Only the list moves, and not the page.
  useEffect(() => {
    const box = list.current, item = box?.querySelector<HTMLElement>('[aria-current=true]')
    if (!box || !item) return
    const [top, end] = [item.offsetTop - box.offsetTop, item.offsetTop - box.offsetTop + item.offsetHeight]
    if (top < box.scrollTop) box.scrollTop = top - 30
    else if (end > box.scrollTop + box.clientHeight) box.scrollTop = end - box.clientHeight + 30
  }, [place])

  if (!rows.length && !part) return <Empty title={run.state === 'running' ? 'The bench gets ready' : 'No test has run'}>{run.state === 'running' ? 'The first step comes in a moment.' : run.reason}</Empty>
  const open = new Set(failed.filter((t) => t.result && !t.result.cause).map((t) => t.result!.id)).size
  return <div className="browse">
    {rows.length > 0 && <Panel className="tests" flush>
      <div className="bar">
        <SearchBox value={query.get('q') ?? ''} onChange={(q) => setQuery({ q, test: null })} placeholder="Search tests" />
        <Choice label="Tests" value={['', 'failed', 'open'].includes(only) ? only : '…'} onChange={(value) => setQuery({ only: value === '…' ? only : value, test: null })} options={[
          { key: '', title: 'All' }, { key: 'failed', title: 'Failed', count: failed.length },
          ...(open || only === 'open' ? [{ key: 'open', title: 'To review', count: open }] : []),
          ...(['', 'failed', 'open'].includes(only) ? [] : [{ key: '…', title: only[0]!.toUpperCase() + only.slice(1) }]),
        ]} />
        {(teams.length > 1 || team) && <select aria-label="Owner" value={team ?? ''} onChange={(event) => setQuery({ team: event.target.value, test: null })}>
          <option value="">Tests of all teams</option>{[...new Set([...teams, ...(team ? [team] : [])])].map((name) => <option key={name} value={name}>{name === NOBODY ? 'Nobody is named' : name}</option>)}
        </select>}
      </div>
      <nav className="list" ref={list} aria-label="Tests">
        {!shown.length && <p className="soft" style={{ padding: 12 }}>No test fits.</p>}
        {[...groups].map(([component, tests]) => <section key={component}>
          <h3>{component}<span className="num">{tests.length}</span></h3>
          {tests.map((t) => <button key={t.key} className="test" aria-current={t.key === place} onClick={() => choose(t.key)}>
            <StateIcon state={t.state} /><span><b>{t.id}</b><small>{t.title}</small></span>
            {t.result?.change === 'new failure' ? <em>New</em> : t.result?.change === 'fixed' ? <em className="good">Fixed</em> : null}
          </button>)}
        </section>)}
      </nav>
    </Panel>}
    <div style={rows.length ? undefined : { gridColumn: '1 / -1' }}>
      {part && <Detail key={part.key} run={run} part={part} test={test} live={live} now={now} following={!wanted && part.state === 'running'} siblings={failed} onNext={() => next(failed, 1)} />}
    </div>
  </div>
}

function Detail({ run, part, test, live, now, following, siblings, onNext }: { run: Run; part: Part; test?: Row; live: Live; now: number; following: boolean; siblings: Row[]; onNext: () => void }) {
  const canEdit = useCanEdit()
  const [tab, setTab] = useState('steps')
  const result = test?.result
  const id = test?.id.replace(/\[.*/, '')
  const evidence = test?.evidence
  const has = evidence && Object.values(evidence).some((v) => !Array.isArray(v) || v.length)
  // A test that has run in two stages is two times in the list, but it has one result.
  const same = [...new Set(siblings.map((t) => t.result).filter((r) => r && r !== result && !r.cause))] as RunTest[]
  return <Panel><div className="detail">
    <header>
      <div>
        <h2><StateIcon state={part.state} />{test ? <code>{part.id}</code> : `Stage ${part.id}`}</h2>
        {test && <p style={{ marginTop: 3 }}>{part.title}</p>}
        <p className="row soft" style={{ marginTop: 5 }}>
          {part.duration > 0 && <span className="num">{duration(part.duration)}{result?.duration_before ? `, ${duration(result.duration_before)} before` : ''}</span>}
          {result?.change && <Tag tone={result.change === 'fixed' ? 'good' : result.change === 'new failure' ? 'bad' : 'warn'}>{result.change[0]!.toUpperCase() + result.change.slice(1)}</Tag>}
          {test?.owner && <span>Owner: {test.owner}</span>}
          {test?.references?.map((r) => <a key={r} href={`${inProject(run.project, 'coverage')}?q=${encodeURIComponent(r)}`}>{r}</a>)}
        </p>
      </div>
      <div className="actions">
        {test && <a className="button small" href={testPath(run.project, id!)}>Open test</a>}
        {siblings.length > 1 && <button className="button small" onClick={onNext} title="Key f">Next failure<ChevronRight /></button>}
      </div>
    </header>
    {part.reason && <p className={`note reason ${part.state === 'failed' ? 'bad' : part.state === 'error' ? 'warn' : ''}`}>{part.reason}</p>}
    {part.warnings.map((warning) => <p key={warning} className="note warn">{warning}</p>)}
    {result && isBad(part) && <ReviewBox key={result.id} run={run} test={result} open={same} canEdit={canEdit} />}
    {test ? <Tabs value={tab} onChange={setTab} items={[
      { key: 'steps', title: 'Steps', count: part.steps.filter((s) => s.verdict).length },
      ...(has ? [{ key: 'evidence', title: 'Bench at the failure' }] : []),
      ...(run.project ? [{ key: 'history', title: 'History' }] : []),
    ]}>
      {tab === 'steps' ? <Steps part={part} live={live} now={now} following={following} />
        : tab === 'evidence' && evidence ? <EvidenceView evidence={evidence} />
        : <TestHistory project={run.project} test={id!} row={/\[(.*)\]$/.exec(test.id)?.[1] ?? ''} here={run.id} />}
    </Tabs> : <Steps part={part} live={live} now={now} following={following} />}
  </div></Panel>
}

const PHASE: Record<string, string> = { setup: 'Before the test', steps: 'Test', teardown: 'After the test' }

function Steps({ part, live, now, following }: { part: Part; live: Live; now: number; following: boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { if (following) end.current?.scrollIntoView({ block: 'nearest' }) }, [following, part.steps.length])
  const phases = new Set(part.steps.map((s) => s.phase))
  const longest = Math.max(0.001, ...part.steps.filter((s) => s.verdict).map((s) => s.duration))
  const going = live.now?.place === part.key ? live.now : null
  if (!part.steps.length && !going) return <p className="soft">{part.state === 'running' ? 'The first step comes in a moment.' : 'No step was done.'}</p>
  return <div className="scroll"><table className="steps-done" aria-label="Steps">
    <thead><tr><th><span hidden>Result</span></th><th>Step</th><th>Result</th><th className="number">Time</th></tr></thead>
    <tbody>
      {part.steps.map((step, index) => <StepRow key={index} step={step} longest={longest} heading={phases.size > 1 && step.phase !== part.steps[index - 1]?.phase ? PHASE[step.phase] : undefined} />)}
      {going && <tr><td><StateIcon state="running" /></td><td colSpan={2}>{going.text}</td><td className="number">{duration(Math.max(0, (now - Date.parse(going.at)) / 1000))}</td></tr>}
    </tbody>
  </table><div ref={end} /></div>
}

function StepRow({ step, longest, heading }: { step: StepLine; longest: number; heading?: string }) {
  const tone = step.verdict === 'failed' ? 'bad' : step.verdict === 'error' ? 'warn' : step.verdict ? '' : 'group'
  const curves = step.measurements?.filter((m) => (m.samples?.length ?? 0) > 2) ?? []
  // A curve of a good step waits behind a click, so that a long test stays short.
  const drawn = curves.map((m) => <figure key={m.name} style={{ margin: 0 }}><figcaption className="soft">{m.name}{m.unit && ` in ${m.unit}`}</figcaption><CurveChart measurement={m} /></figure>)
  return <>
    {heading && <tr className="phase"><th colSpan={4}>{heading}</th></tr>}
    <tr className={tone}>
      <td>{step.verdict && <StateIcon state={step.verdict} />}</td>
      <td style={{ paddingLeft: step.depth * 20 + 12 }}>{step.text}{step.log?.length > 0 && <details><summary>Output</summary><pre>{step.log.join('\n')}</pre></details>}</td>
      <td className="result">
        {step.expected && <span className="expected">Expected: {step.expected}</span>}{step.detail && <span>{step.detail}</span>}
        {!step.detail && step.measurements?.filter((m) => m.verdict === 'failed').map((m) => <span key={m.name} className="expected">{m.name}: <b className="num">{number(m.value)} {m.unit}</b>, allowed {limits(m)}</span>)}
        {drawn.length > 0 && (tone === 'bad' ? <div className="measured">{drawn}</div> : <details className="measured"><summary>Show the curve</summary>{drawn}</details>)}
      </td>
      <td className="number" title={`${step.start} s after the start of the test`}>{step.verdict && <span className="took">{duration(step.duration)}<i style={{ width: `${(step.duration / longest) * 100}%` }} aria-hidden /></span>}</td>
    </tr>
  </>
}

/** Supply and bus at the moment of the first failure */
function EvidenceView({ evidence }: { evidence: Evidence }) {
  const others = Object.entries(evidence).filter(([key]) => key !== 'supply' && key !== 'trace')
  return <div className="stack">
    {evidence.supply && evidence.supply.length > 0 && <div><h3>Power supply</h3><dl className="facts">{evidence.supply.map((s) => (
      <div key={s.rail}><dt>{s.rail}</dt><dd className="num">{s.problem ?? `${number(s.voltage ?? 0)} V, ${number(s.current ?? 0)} A`}</dd></div>
    ))}</dl></div>}
    {evidence.trace && evidence.trace.length > 0 && <div><h3>Last {evidence.trace.length} messages on the bus</h3>
      <div className="low" tabIndex={0} role="region" aria-label="Messages on the bus"><table className="trace mono">
        <thead><tr><th className="number">Time</th><th>Bus</th><th>Direction</th><th>ID</th><th>Message</th><th>Data</th><th>Signals</th></tr></thead>
        <tbody>{evidence.trace.map((t, index) => <tr key={index} className={t.direction === 'from ECU' ? 'ecu' : ''}>
          <td className="number">{t.time.toFixed(3)}</td><td>{t.bus}</td><td>{t.direction}</td><td>{t.id.toString(16).toUpperCase().padStart(3, '0')}</td><td>{t.name}</td><td>{t.data}</td>
          <td>{Object.entries(t.signals ?? {}).map(([name, value]) => `${name} ${value}`).join(', ')}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="soft" style={{ marginTop: 6 }}>Times are in seconds, IDs and data are hexadecimal. The blue mark is a message from the ECU.</p></div>}
    {others.map(([name, value]) => <div key={name}><h3>{name}</h3><pre>{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre></div>)}
  </div>
}

export const ResultRows = ({ rows }: { rows: { key: string; status: State; reason: string; title?: string }[] }) => (
  <Table label="Tests in this project" rows={rows} rowKey={(r) => r.key} columns={[
    { key: 'state', title: 'State', kind: 'tight', cell: (r) => <Badge state={r.status} /> }, { key: 'key', title: 'Test', cell: (r) => <code>{r.key}</code> }, { key: 'about', title: 'About', kind: 'wide', cell: (r) => r.reason || r.title },
  ]} />
)
