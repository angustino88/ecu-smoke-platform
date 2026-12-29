import { useState } from 'react'
import { call, type Run } from '../api'
import { useApp, useBenches, useBuilds, usePipelines, useReload } from '../data'
import { go, runPath } from '../router'
import { cell, show } from '../steps/form'
import { Dialog, Empty, Failure, Field, toast, useAction } from '../ui'

export function StartRun({ pipeline: chosen, build: chosenBuild, onClose }: { pipeline?: number; build?: number; onClose: () => void }) {
  const { project } = useApp()
  const pipelines = usePipelines(project).data
  const builds = useBuilds(project).data?.filter((b) => b.complete)
  const benches = useBenches().data
  const reload = useReload()
  const { busy, error, act } = useAction()
  const [pipelineId, setPipeline] = useState(chosen)
  const [buildId, setBuild] = useState<number | null | undefined>(chosenBuild)
  const [bench, setBench] = useState('')
  const [changed, setChanged] = useState<Record<string, string>>({})
  if (!pipelines || !builds || !benches) return null

  const pipeline = pipelines.find((p) => p.id === pipelineId) ?? pipelines[0]
  const build = buildId === undefined ? builds[0]?.id ?? null : buildId
  const variables = pipeline?.content.variables ?? {}
  const start = () => act(async () => {
    const values = Object.fromEntries(Object.entries(changed).filter(([name]) => name in variables).map(([name, text]) => [name, cell(text) ?? '']))
    const run = await call<Run>('POST', '/runs', { pipeline_id: pipeline!.id, build_id: build, bench: bench || null, variables: values })
    await reload('runs')
    onClose()
    toast(`Run ${run.id} has started`)
    void go(runPath(run.id))
  })
  return <Dialog title="Start a run" onClose={onClose}>
    {!pipeline ? <Empty title="This project has no pipeline yet">Make one on the page Pipelines.</Empty> : (
      <form onSubmit={(event) => { event.preventDefault(); void start() }}>
        <Field label="Pipeline">
          <select value={pipeline.id} onChange={(event) => setPipeline(Number(event.target.value))}>{pipelines.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        </Field>
        <Field label="Build" hint={build === null ? 'The software that is already in the ECU is tested. A stage that flashes needs a build.' : undefined}>
          <select value={build ?? ''} onChange={(event) => setBuild(event.target.value ? Number(event.target.value) : null)}>
            {builds.map((b) => <option key={b.id} value={b.id}>{b.version}{b.note && `, ${b.note}`}</option>)}
            <option value="">Without a build</option>
          </select>
        </Field>
        <Field label="Bench">
          <select value={bench} onChange={(event) => setBench(event.target.value)}>
            <option value="">The first free one that fits</option>
            {benches.map((b) => <option key={b.name} value={b.name}>{b.name}{b.online ? b.blocked ? ' (blocked)' : b.run ? ' (works)' : '' : ' (offline)'}</option>)}
          </select>
        </Field>
        {Object.entries(variables).map(([name, value]) => (
          <Field key={name} label={name}><input value={changed[name] ?? show(value)} onChange={(event) => setChanged({ ...changed, [name]: event.target.value })} /></Field>
        ))}
        <Failure error={error} />
        <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy}>Start</button></footer>
      </form>
    )}
  </Dialog>
}
