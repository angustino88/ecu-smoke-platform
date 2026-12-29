import { ChevronDown, ChevronLeft, ChevronRight, History, Play, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { call, e, type Pipeline, type PipelineContent, type PlannedStage, type Stage } from '../api'
import { useApp, useCanEdit, usePipelines, useReload, useSteps } from '../data'
import { go, inProject, saved, useUnsaved } from '../router'
import { cell, hexed, show } from '../steps/form'
import { StepList } from '../steps/StepList'
import { Yaml } from '../steps/Yaml'
import { Badge, Empty, Failure, Field, IconButton, Loading, Menu, Page, Panel, SaveButton, sure, Tabs, toast, useAction } from '../ui'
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
  if (!data) return error ? <Failure error={error} /> : <Loading />
  if (!pipeline && id !== 'new') return <Empty title="This pipeline does not exist">Maybe it was deleted, or it belongs to another project.</Empty>
  return <Editor key={`${id}/${pipeline?.version}`} pipeline={pipeline} />
}

function Editor({ pipeline }: { pipeline?: Pipeline }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const infos = useSteps().data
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
    toast('The pipeline is saved')
    void go(inProject(project, 'pipelines', answer.id))
  })
  const remove = async () => {
    if (!(await sure(`Delete the pipeline ${pipeline!.name}?`, 'Its times are deleted too. Its old runs stay.', 'Delete the pipeline'))) return
    void act(async () => { await call('DELETE', `/pipelines/${pipeline!.id}`); saved(); await reload('pipelines'); void go(inProject(project, 'pipelines')) })
  }
  const move = (to: number) => { const stages = [...content.stages]; stages.splice(to, 0, ...stages.splice(chosen, 1)); change({ ...content, stages }); setChosen(to) }
  return <Page
    crumbs={[{ title: 'Pipelines', to: inProject(project, 'pipelines') }]}
    title={pipeline ? pipeline.name : 'New pipeline'} about={changed ? 'Not saved yet' : pipeline && `Version ${pipeline.version}, ${pipeline.changed_by}`}
    actions={canEdit && <>
      <button className="button" disabled={busy} onClick={() => void act(async () => setChecked(await call('POST', `/projects/${e(project)}/check`, { kind: 'pipeline', content })))}>Check</button>
      {pipeline && <button className="button" disabled={changed} title={changed ? 'Save first' : undefined} onClick={() => setStarting(true)}><Play />Run</button>}
      <SaveButton disabled={busy || !name.trim() || !changed} save={() => void save()} />
      {pipeline && <Menu trigger={<button className="button">More<ChevronDown /></button>} items={[
        { name: 'Versions', icon: <History />, onSelect: () => setVersions(true) }, { name: 'Delete', icon: <Trash2 />, danger: true, onSelect: () => void remove() },
      ]} />}
    </>}
  >
    <Failure error={error} />
    {checked && <Panel title="Result of the check" flush><div className="lines">{checked.map((s) => <div key={s.key}><Badge state={s.status} /><span><b>{s.key}</b> {s.reason || (s.needs.length ? <small>Needs {s.needs.join(', ')}</small> : '')}</span></div>)}</div></Panel>}
    <Tabs value={asText ? 'yaml' : 'form'} onChange={(tab) => setAsText(tab === 'yaml')} items={[{ key: 'form', title: 'Form' }, { key: 'yaml', title: 'YAML' }]}>
      {asText ? <Yaml label="Pipeline as YAML" value={content} words={infos?.map((i) => i.name)} readOnly={!canEdit} onChange={change} /> : <fieldset disabled={!canEdit} className="stack">
        <div className="halves">
          <Panel title="About the pipeline"><div className="stack">
            {!pipeline && <Field label="Name"><input autoFocus maxLength={60} value={name} onChange={(event) => { setName(event.target.value.replace(/[/\\]/g, '-')); setChanged(true) }} /></Field>}
            <Field label="Description"><input value={content.description ?? ''} onChange={(event) => change({ ...content, description: event.target.value })} /></Field>
          </div></Panel>
          <Variables value={content.variables ?? {}} onChange={(variables) => change({ ...content, variables })} />
        </div>
        <ol className="stages" aria-label="Stages">
          {(content.stages ?? []).map((s, index) => <li key={index}>
            <button type="button" className="stage" aria-pressed={s === stage} onClick={() => setChosen(index)}><span><strong>{s.name}</strong><small>{s.steps?.length ?? 0} {s.steps?.length === 1 ? 'step' : 'steps'}{s.when && s.when !== 'success' ? `, ${WHEN[s.when]?.toLowerCase()}` : ''}</small></span></button>
          </li>)}
          <li><button type="button" className="stage new" onClick={() => { change({ ...content, stages: [...(content.stages ?? []), { name: `Stage ${(content.stages?.length ?? 0) + 1}`, steps: [] }] }); setChosen(content.stages?.length ?? 0) }}><Plus />Add stage</button></li>
        </ol>
        {stage && <Panel title={`Stage ${stage.name}`} actions={<>
          <IconButton name="Move the stage earlier" disabled={!chosen} onClick={() => move(chosen - 1)}><ChevronLeft /></IconButton>
          <IconButton name="Move the stage later" disabled={chosen >= content.stages.length - 1} onClick={() => move(chosen + 1)}><ChevronRight /></IconButton>
          <button type="button" className="button small danger" disabled={content.stages.length < 2} onClick={() => { change({ ...content, stages: content.stages.toSpliced(chosen, 1) }); setChosen(Math.max(0, chosen - 1)) }}>Remove stage</button>
        </>}><div className="stack">
          <div className="grid">
            <Field label="Stage"><input maxLength={60} value={stage.name} onChange={(event) => setStage({ name: event.target.value })} /></Field>
            <Field label="Runs"><select value={stage.when ?? 'success'} onChange={(event) => setStage({ when: event.target.value })}>{Object.entries(WHEN).map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></Field>
            <Field label="More tries"><input type="number" min={0} max={5} value={stage.retries ?? 0} onChange={(event) => setStage({ retries: Number(event.target.value) })} /></Field>
            <Field label="Longest time"><input placeholder="2h" value={stage.timeout ?? ''} onChange={(event) => setStage({ timeout: event.target.value || undefined })} /></Field>
          </div>
          <StepList key={chosen} pipeline steps={stage.steps ?? []} onChange={(steps) => setStage({ steps })} />
        </div></Panel>}
      </fieldset>}
    </Tabs>
    {starting && <StartRun pipeline={pipeline!.id} onClose={() => setStarting(false)} />}
    {versions && <Versions kind="pipeline" project={project} name={pipeline!.name} onClose={() => setVersions(false)} onUse={(old) => { change(old as unknown as PipelineContent); setAsText(false); setVersions(false) }} />}
  </Page>
}

const WHEN: Record<string, string> = { success: 'After success', failure: 'Only after a failure', always: 'Always' }

function Variables({ value, onChange }: { value: Record<string, unknown>; onChange: (value: Record<string, unknown>) => void }) {
  const entries = Object.entries(value)
  const set = (index: number, name: string, text: unknown) => onChange(Object.fromEntries(entries.with(index, [name, text])))
  return <Panel title="Variables" about={<>Steps use them as <code>{'${var.name}'}</code>. A person can change them at the start of a run</>}><div className="stack" style={{ gap: 8 }}>
    {entries.map(([name, preset], index) => <div key={index} className="add">
      <input aria-label="Name of a variable" value={name} onChange={(event) => set(index, event.target.value.replace(/\W/g, '_'), preset)} />
      <input aria-label={`Value of ${name}`} value={show(preset)} onChange={(event) => set(index, name, event.target.value)} onBlur={(event) => set(index, name, cell(event.target.value) ?? '')} />
      <IconButton name={`Remove ${name}`} onClick={() => onChange(Object.fromEntries(entries.toSpliced(index, 1)))}><Trash2 /></IconButton>
    </div>)}
    <button type="button" className="button small" style={{ justifySelf: 'start' }} onClick={() => onChange({ ...value, [`name${entries.length + 1}`]: '' })}><Plus />Add variable</button>
  </div></Panel>
}
