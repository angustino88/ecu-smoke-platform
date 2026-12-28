import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { call, e, get, type Run, type Step, type TestContent, type TestDetail, type TestRow } from '../api'
import { useApp, useBenches, useCanEdit, useNames, useReload } from '../data'
import { go, link, saved, useUnsaved } from '../router'
import { hexed, toYaml } from '../steps/form'
import { StepList } from '../steps/StepList'
import { YamlBox } from '../steps/YamlBox'
import { Badge, Dialog, Failure, Field, Page, Time, useAction } from '../ui'
import { ORIGIN } from './TestsPage'
import { Versions } from './Versions'

const NEW: TestContent = { id: '', title: '', steps: [] }

export function TestPage({ id, copyOf }: { id: string; copyOf?: string }) {
  const { project } = useApp()
  const name = copyOf ?? id
  const { data, error } = useQuery({ queryKey: ['test', project, name], queryFn: () => get<TestDetail>(`/projects/${e(project)}/tests/${e(name)}`), enabled: name !== 'new' })
  const [editing, setEditing] = useState(false)
  if (name === 'new') return <Editor content={NEW} version={null} />
  if (!data) return <Failure error={error} />
  if (copyOf) return <Editor content={{ ...data.content, id: '' }} version={null} />
  return editing ? <Editor key={data.version} content={data.content} version={data.version} onClose={() => setEditing(false)} /> : <Detail id={id} test={data} onEdit={() => setEditing(true)} />
}

const PART: Record<string, string> = { before: 'Before the test', steps: 'Test', after: 'After the test' }

function Detail({ id, test, onEdit }: { id: string; test: TestDetail; onEdit: () => void }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [trying, setTrying] = useState(false)
  const [versions, setVersions] = useState(false)
  const { busy, error, act } = useAction()
  const { content } = test
  const web = test.origin === 'web'
  return <Page title={<>{id} <span className="number">{content.title}</span></>} actions={canEdit && <>
    {web && <button onClick={() => setVersions(true)}>Versions</button>}
    {web && <button disabled={busy} onClick={() => { if (confirm(`Delete the test ${id}?`)) void act(async () => { await call('DELETE', `/projects/${e(project)}/tests/${e(id)}`); await reload('tests'); go('tests') }) }}>Delete</button>}
    <button onClick={() => go('tests', 'new', id)}>Copy as a new test</button>
    <button onClick={() => setTrying(true)}>Try on a bench</button>
    {web && <button className="main" onClick={onEdit}>Edit</button>}
  </>}>
    <Failure error={error} />
    <dl className="facts">
      <dt>From</dt><dd>{ORIGIN[test.origin]}{web && <>, version {test.version}, {test.changed_by}, <Time at={test.changed_at} /></>}</dd>
      <dt>Level</dt><dd>{content.level === 'smoke' ? 'Smoke' : 'Full'}</dd>
      {content.for_each && <><dt>One result for each row of</dt><dd><a href={link('data')}>{content.for_each}</a></dd></>}
      {content.references?.length ? <><dt>References</dt><dd>{content.references.join(', ')}</dd></> : null}
    </dl>
    {content.objective && <p className="objective">{content.objective}</p>}
    <table className="specification">
      <thead><tr><th>Step</th><th>Action</th><th>Expected result</th></tr></thead>
      <tbody>{test.specification.map((row, index) => <SpecificationRow key={index} row={row} heading={row.part !== test.specification[index - 1]?.part} />)}</tbody>
    </table>
    {content.data && Object.keys(content.data).length > 0 && <><h2>Project data that it uses</h2>
      <dl className="data-used">{Object.entries(content.data).map(([name, about]) => <div key={name}><dt><a href={link('data')}><code>{name}</code></a></dt><dd>{about}</dd></div>)}</dl></>}
    <h2>In this project</h2>
    <Results rows={test.results} />
    <details><summary>As YAML</summary><pre>{toYaml(content)}</pre></details>
    {trying && <TryDialog test={content} onClose={() => setTrying(false)} />}
    {versions && <Versions kind="test" project={project} name={id} onClose={() => setVersions(false)} onUse={() => { setVersions(false); onEdit() }} />}
  </Page>
}

const SpecificationRow = ({ row, heading }: { row: TestDetail['specification'][number]; heading: boolean }) => <>
  {heading && <tr className="phase"><th colSpan={3}>{PART[row.part]}</th></tr>}
  <tr><td>{row.place}</td><td style={{ paddingLeft: (row.place.split('.').length - 1) * 20 + 8 }}>{row.action}</td><td>{row.expected}</td></tr>
</>

export const Results = ({ rows }: { rows: TestRow[] }) => (
  <table><tbody>{rows.map((r) => <tr key={r.key}><td><Badge state={r.status} /></td><td>{r.key}</td><td className="wide">{r.reason || r.title}</td></tr>)}</tbody></table>
)

export function TryDialog({ test, onClose }: { test: TestContent; onClose: () => void }) {
  const { project } = useApp()
  const benches = useBenches().data
  const [bench, setBench] = useState('')
  const reload = useReload()
  const { busy, error, act } = useAction()
  if (!benches) return null
  const chosen = bench || benches.find((b) => b.online)?.name || benches[0]?.name || ''
  return <Dialog title={`Try ${test.id || 'this test'}`} onClose={onClose}>
    <form onSubmit={(event) => { event.preventDefault(); void act(async () => { const run = await call<Run>('POST', '/runs', { kind: 'try', project, bench: chosen, test }); await reload('runs'); onClose(); window.open(link('runs', run.id), '_blank') }) }}>
      <p className="hint">Only this test runs, also if it is not saved yet. The result opens in a new tab and does not count for the history.</p>
      <Field label="Bench"><select value={chosen} onChange={(event) => setBench(event.target.value)}>{benches.map((b) => <option key={b.name} value={b.name}>{b.name}{b.online ? '' : ' (offline)'}</option>)}</select></Field>
      <Failure error={error} />
      <footer><button type="button" onClick={onClose}>Cancel</button><button className="main" disabled={busy}>Start</button></footer>
    </form>
  </Dialog>
}

function Editor({ content: start, version, onClose }: { content: TestContent; version: number | null; onClose?: () => void }) {
  const { project } = useApp()
  const names = useNames(project).data
  const reload = useReload()
  const [content, setContent] = useState<TestContent>(() => hexed(start))
  const [changed, setChanged] = useState(false)
  const [asText, setAsText] = useState(false)
  const [trying, setTrying] = useState(false)
  const [results, setResults] = useState<TestRow[] | null>(null)
  const { busy, error, act } = useAction()
  useUnsaved(changed)
  const set = (next: Partial<TestContent>) => { setContent({ ...content, ...next }); setChanged(true); setResults(null) }
  const save = () => act(async () => {
    await call('PUT', `/projects/${e(project)}/tests/${e(content.id)}`, { content, version })
    setChanged(false)
    saved()
    await reload('tests', 'test', 'names', 'data')
    onClose?.()
    go('tests', content.id)
  })
  const steps = (name: 'setup' | 'steps' | 'teardown') => <StepList steps={(content[name] as Step[] | undefined) ?? []} onChange={(value) => set({ [name]: value })} />
  return <Page title={version === null ? 'New test' : start.id} actions={<>
    {onClose && <button onClick={() => { if (!changed || confirm('Close without saving?')) onClose() }}>Close</button>}
    <button disabled={busy} onClick={() => void act(async () => setResults(await call('POST', `/projects/${e(project)}/check`, { kind: 'test', content })))}>Check</button>
    <button disabled={!content.id} onClick={() => setTrying(true)}>Try on a bench</button>
    <button className="main" disabled={busy || !changed || !content.id} onClick={() => void save()}>Save</button>
  </>}>
    <Failure error={error} />
    {results && <Results rows={results} />}
    <div className="tabs" role="tablist"><button role="tab" aria-selected={!asText} onClick={() => setAsText(false)}>Form</button><button role="tab" aria-selected={asText} onClick={() => setAsText(true)}>YAML</button></div>
    {asText ? <YamlBox label="Test as YAML" value={content} onChange={(value) => set(value)} /> : <>
      <div className="grid">
        {version === null && <Field label="ID" hint="Component, topic, three digits: COM-LAMP-001"><input autoFocus value={content.id} onChange={(event) => set({ id: event.target.value.toUpperCase() })} /></Field>}
        <Field label="Title"><input value={content.title} onChange={(event) => set({ title: event.target.value })} /></Field>
        <Field label="Level" hint="Smoke: the short run after each build"><select value={content.level ?? 'full'} onChange={(event) => set({ level: event.target.value })}><option value="smoke">Smoke</option><option value="full">Full</option></select></Field>
        <Field label="One result for each row of"><select value={content.for_each ?? ''} onChange={(event) => set({ for_each: event.target.value || undefined })}><option value="">No list</option>{names?.lists.map((l) => <option key={l}>{l}</option>)}</select></Field>
        <Field label="References"><input value={content.references?.join(', ') ?? ''} placeholder="Requirements, with a comma" onChange={(event) => set({ references: event.target.value ? event.target.value.split(/, ?/) : undefined })} /></Field>
      </div>
      <Field label="Why this test exists"><textarea rows={2} value={content.objective ?? ''} onChange={(event) => set({ objective: event.target.value || undefined })} /></Field>
      <h2>Before the test</h2>{steps('setup')}
      <h2>Test</h2>{steps('steps')}
      <h2>After the test, also if it has failed</h2>{steps('teardown')}
    </>}
    {trying && <TryDialog test={content} onClose={() => setTrying(false)} />}
  </Page>
}
