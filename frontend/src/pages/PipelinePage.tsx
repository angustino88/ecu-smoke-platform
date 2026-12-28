import { useState } from 'react'
import { call, e, type Pipeline, type PipelineContent, type PlannedStage, type Stage } from '../api'
import { useApp, useCanEdit, usePipelines, useReload } from '../data'
import { go, saved, useUnsaved } from '../router'
import { cell, hexed, show } from '../steps/form'
import { StepList } from '../steps/StepList'
import { YamlBox } from '../steps/YamlBox'
import { Badge, Empty, Failure, Field, Page, useAction } from '../ui'
import { StartRun } from './StartRun'
import { Versions } from './Versions'

const NEW: PipelineContent = {
  description: '',
  stages: [
    { name: 'Smoke', steps: [{ 'suite.run': 'smoke' }] },
    { name: 'All tests', steps: [{ 'suite.run': 'full' }] },
    { name: 'Switch off', when: 'always', steps: [{ 'power.off': null }] },
  ],
}

export function PipelinePage({ id }: { id: string }) {
  const { project } = useApp()
  const { data, error } = usePipelines(project)
  const pipeline = data?.find((p) => String(p.id) === id)
  if (!data) return <Failure error={error} />
  if (!pipeline && id !== 'new') return <Empty>This pipeline does not exist, or it belongs to another project.</Empty>
  return <Editor key={`${id}/${pipeline?.version}`} pipeline={pipeline} />
}

function Editor({ pipeline }: { pipeline?: Pipeline }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [name, setName] = useState(pipeline?.name ?? '')
  const [content, setContent] = useState<PipelineContent>(() => hexed(pipeline?.content ?? NEW))
  const [changed, setChanged] = useState(false)
  const [chosen, setChosen] = useState(0)
  const [asText, setAsText] = useState(false)
  const [starting, setStarting] = useState(false)
  const [versions, setVersions] = useState(false)
  const [checked, setChecked] = useState<PlannedStage[] | null>(null)
  const { busy, error, act } = useAction()
  useUnsaved(changed)

  const change = (next: PipelineContent) => { setContent(next); setChanged(true); setChecked(null) }
  const stage = content.stages?.[chosen] ?? content.stages?.[0]
  const setStage = (next: Partial<Stage>) => change({ ...content, stages: content.stages.with(Math.min(chosen, content.stages.length - 1), { ...stage!, ...next }) })
  const save = () => act(async () => {
    const answer = await call<{ id: number }>('PUT', `/projects/${e(project)}/pipelines/${e(name.trim())}`, { content, version: pipeline?.version ?? null })
    setChanged(false)
    saved()
    await reload('pipelines')
    go('pipelines', answer.id)
  })
  return <Page
    title={pipeline ? pipeline.name : 'New pipeline'}
    actions={canEdit && <>
      {pipeline && <button onClick={() => setVersions(true)}>Versions</button>}
      {pipeline && <button disabled={busy} onClick={() => { if (confirm(`Delete the pipeline ${pipeline.name}? Its old runs stay.`)) void act(async () => { await call('DELETE', `/pipelines/${pipeline.id}`); saved(); await reload('pipelines'); go('pipelines') }) }}>Delete</button>}
      <button disabled={busy} onClick={() => void act(async () => setChecked(await call('POST', `/projects/${e(project)}/check`, { kind: 'pipeline', content })))}>Check</button>
      {pipeline && <button disabled={changed} title={changed ? 'Save first' : undefined} onClick={() => setStarting(true)}>Run</button>}
      <button className="main" disabled={busy || !name.trim() || !changed} onClick={() => void save()}>Save</button>
    </>}
  >
    <Failure error={error} />
    {checked && <div className="checked">{checked.map((s) => <p key={s.key}><Badge state={s.status}>{s.key}</Badge> {s.reason || (s.needs.length ? `Needs ${s.needs.join(', ')}` : '')}</p>)}</div>}
    <div className="tabs" role="tablist">
      <button role="tab" aria-selected={!asText} onClick={() => setAsText(false)}>Form</button><button role="tab" aria-selected={asText} onClick={() => setAsText(true)}>YAML</button>
    </div>
    {asText ? <YamlBox label="Pipeline as YAML" value={content} onChange={change} /> : <fieldset disabled={!canEdit}>
      <div className="grid">
        {!pipeline && <Field label="Name"><input autoFocus maxLength={60} value={name} onChange={(event) => { setName(event.target.value.replace(/[/\\]/g, '-')); setChanged(true) }} /></Field>}
        <Field label="Description"><input value={content.description ?? ''} onChange={(event) => change({ ...content, description: event.target.value })} /></Field>
      </div>
      <Variables value={content.variables ?? {}} onChange={(variables) => change({ ...content, variables })} />
      <ol className="stages">
        {(content.stages ?? []).map((s, index) => <li key={index}>
          <button className={`stage ${s === stage ? 'chosen' : ''}`} onClick={() => setChosen(index)}><span><strong>{s.name}</strong><small>{s.steps?.length ?? 0} {s.steps?.length === 1 ? 'step' : 'steps'}{s.when && s.when !== 'success' ? `, ${WHEN[s.when]?.toLowerCase()}` : ''}</small></span></button>
        </li>)}
        <li><button className="stage new" onClick={() => { change({ ...content, stages: [...(content.stages ?? []), { name: `Stage ${(content.stages?.length ?? 0) + 1}`, steps: [] }] }); setChosen(content.stages?.length ?? 0) }}>Add stage</button></li>
      </ol>
      {stage && <section className="panel">
        <div className="grid">
          <Field label="Stage"><input maxLength={60} value={stage.name} onChange={(event) => setStage({ name: event.target.value })} /></Field>
          <Field label="Runs"><select value={stage.when ?? 'success'} onChange={(event) => setStage({ when: event.target.value })}>{Object.entries(WHEN).map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></Field>
          <Field label="More tries"><input type="number" min={0} max={5} value={stage.retries ?? 0} onChange={(event) => setStage({ retries: Number(event.target.value) })} /></Field>
          <Field label="Longest time"><input placeholder="2h" value={stage.timeout ?? ''} onChange={(event) => setStage({ timeout: event.target.value || undefined })} /></Field>
          <div className="tools">
            <button disabled={!chosen} onClick={() => { const stages = [...content.stages]; stages.splice(chosen - 1, 0, ...stages.splice(chosen, 1)); change({ ...content, stages }); setChosen(chosen - 1) }}>Earlier</button>
            <button disabled={content.stages.length < 2} onClick={() => { change({ ...content, stages: content.stages.toSpliced(chosen, 1) }); setChosen(Math.max(0, chosen - 1)) }}>Remove stage</button>
          </div>
        </div>
        <StepList key={chosen} pipeline steps={stage.steps ?? []} onChange={(steps) => setStage({ steps })} />
      </section>}
    </fieldset>}
    {starting && <StartRun pipeline={pipeline!.id} onClose={() => setStarting(false)} />}
    {versions && <Versions kind="pipeline" project={project} name={pipeline!.name} onClose={() => setVersions(false)} onUse={(old) => { change(old as unknown as PipelineContent); setAsText(false); setVersions(false) }} />}
  </Page>
}

const WHEN: Record<string, string> = { success: 'After success', failure: 'Only after a failure', always: 'Always' }

function Variables({ value, onChange }: { value: Record<string, unknown>; onChange: (value: Record<string, unknown>) => void }) {
  const entries = Object.entries(value)
  const set = (index: number, name: string, text: unknown) => onChange(Object.fromEntries(entries.with(index, [name, text])))
  return <section className="variables">
    <h2>Variables</h2>
    {entries.map(([name, preset], index) => <div key={index}>
      <input aria-label="Name" value={name} onChange={(event) => set(index, event.target.value.replace(/\W/g, '_'), preset)} />
      <input aria-label={`Value of ${name}`} value={show(preset)} onChange={(event) => set(index, name, event.target.value)} onBlur={(event) => set(index, name, cell(event.target.value) ?? '')} />
      <button className="plain" aria-label={`Remove ${name}`} onClick={() => onChange(Object.fromEntries(entries.toSpliced(index, 1)))}>✕</button>
    </div>)}
    <button className="plain" onClick={() => onChange({ ...value, [`name${entries.length + 1}`]: '' })}>Add variable</button>
    <p className="hint">Steps use them as {'${var.name}'}. A person can change them at the start of a run.</p>
  </section>
}
