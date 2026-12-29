import { useQuery } from '@tanstack/react-query'
import { ChevronDown, FileCode2, History } from 'lucide-react'
import { useState } from 'react'
import { call, e, get, type Own, type ProjectData, type TestRow } from '../api'
import { useApp, useCanEdit, useReload } from '../data'
import { saved, testPath, useQueryState, useUnsaved } from '../router'
import { hexed } from '../steps/form'
import { Yaml } from '../steps/Yaml'
import { Failure, Loading, Menu, Page, SaveButton, sure, Tabs, Tag, Time, toast, useAction } from '../ui'
import { DataDecisions } from './DataDecisions'
import { DataLists } from './DataLists'
import { DataValues } from './DataValues'
import { decisions, isOwn, whole } from './layers'
import { tidy, unfinished } from './table'
import { Versions } from './Versions'

export const useProjectData = (project: string) =>
  useQuery({ queryKey: ['data', project], queryFn: () => get<ProjectData>(`/projects/${e(project)}/data`), refetchOnWindowFocus: false })
/** What is loaded again after the project data has changed */
export const DATA_KEYS = ['data', 'tests', 'test', 'names', 'coverage']

export function DataPage() {
  const { project } = useApp()
  const { data, error } = useProjectData(project)
  return data ? <Editor key={`${project}/${data.version}`} data={data} /> : error ? <Failure error={error} /> : <Loading rows={12} />
}

function Editor({ data }: { data: ProjectData }) {
  const { project } = useApp()
  const canEdit = useCanEdit()
  const reload = useReload()
  const [content, setContent] = useState<Own>(() => hexed(whole(data.content)))
  const [changed, setChanged] = useState(false)
  const [query, setQuery] = useQueryState()
  const tab = query.get('tab') ?? 'values'
  const [versions, setVersions] = useState(false)
  const [problems, setProblems] = useState<TestRow[] | null>(null)
  const { busy, error, act } = useAction()
  useUnsaved(changed)
  const set = (next: Partial<Own>) => { setContent({ ...content, ...next }); setChanged(true); setProblems(null) }
  const save = () => act(async () => {
    const next = tidy(content)
    const wrong = unfinished(next, data.lists)
    if (wrong.length) throw new Error(wrong.join('\n'))
    const answer = await call<{ results: TestRow[] }>('PUT', `/projects/${e(project)}/data`, { content: next, version: data.version })
    setProblems(answer.results.filter((r) => r.status === 'invalid'))
    setChanged(false)
    saved()
    toast('The project data is saved')
    await reload(...DATA_KEYS)
  })
  const back = async () => {
    if (!(await sure('Use the file in Git again?', 'The values on this page do not count any more. Their versions stay.', 'Use the project file'))) return
    void act(async () => { await call('DELETE', `/projects/${e(project)}/data`); saved(); await reload(...DATA_KEYS) })
  }
  return <Page title="Project data" about={<>What makes the shared tests fit this ECU. {data.version
    ? <>Version {data.version}, {data.changed_by}, <Time at={data.changed_at} />. This page counts, and not the values in the project file.</>
    : 'From the project file in Git. After the first save, this page counts and not the file.'}</>} actions={canEdit && <>
    {data.version && <Menu trigger={<button className="button">More<ChevronDown /></button>} items={[
      { name: 'Versions', icon: <History />, onSelect: () => setVersions(true) }, { name: 'Use the project file', icon: <FileCode2 />, about: 'The state in Git', onSelect: () => void back() },
    ]} />}
    <SaveButton disabled={busy || !changed} save={() => void save()} />
  </>}>
    <Failure error={error} />
    {problems?.map((r) => <p key={r.key} className="note bad"><a href={testPath(project, r.id)}>{r.key}</a>: {r.reason}</p>)}
    <Stack data={data} />
    {data.hints.length > 0 && <div className="note warn"><strong>This looks like a mistake</strong><ul className="points">{data.hints.map((hint) => <li key={hint}>{hint}</li>)}</ul></div>}
    <Tabs value={tab} onChange={(next) => setQuery({ tab: next === 'values' ? null : next, from: null, list: null, q: null })} items={[
      { key: 'values', title: 'Values', count: data.values.length }, { key: 'lists', title: 'Lists', count: data.lists.length },
      { key: 'decisions', title: 'Changes to shared tests', count: decisions(content).length + data.changes.filter((c) => !isOwn(c.by)).length }, { key: 'yaml', title: 'YAML' },
    ]}>
      {tab === 'yaml' ? <div className="stack"><p className="soft">Only what this project says itself, as in its file in Git. The layers below give the rest.</p>
        <Yaml label="Data as YAML" value={content} readOnly={!canEdit} onChange={(value: Partial<Own> | null) => set(whole(value ?? {}))} /></div>
        : tab === 'lists' ? <DataLists data={data} own={content.lists} canEdit={canEdit} onChange={(lists) => set({ lists })} />
        : tab === 'decisions' ? <DataDecisions data={data} own={content} canEdit={canEdit} onChange={set} />
        : <DataValues data={data} own={content.values} canEdit={canEdit} onChange={(values) => set({ values })} />}
    </Tabs>
    {versions && <Versions kind="data" project={project} name="data" onClose={() => setVersions(false)} onUse={(old) => { set(whole(hexed(old))); setVersions(false) }} />}
  </Page>
}

/** Who gives something to this project. Each layer counts more than the one before it. */
function Stack({ data }: { data: ProjectData }) {
  const given = (key: string) => data.values.filter((v) => v.origin === key || (key === 'project' && isOwn(v.origin))).length
  const count = (number: number, one: string) => number > 0 && `${number} ${one}${number === 1 ? '' : 's'}`
  return <ol className="layers" aria-label="Layers of this project">{data.layers.map((layer) => {
    const mine = layer.key === 'project'
    return <li key={layer.key} className={mine ? 'mine' : ''}>
      <div className="row"><strong>{mine ? 'This project' : layer.name}</strong>{layer.version && <Tag>{layer.version}</Tag>}</div>
      <span className="soft">{mine ? layer.name : layer.team || 'No team yet'}</span>
      <small>{[count(layer.tests, 'test'), count(given(layer.key), 'value')].filter(Boolean).join(', ') || 'No tests and no values'}</small>
      {Object.keys(layer.needs).length > 0 && <small>Needs {Object.entries(layer.needs).map(([name, version]) => `${name} ${version}`).join(', ')}</small>}
    </li>
  })}</ol>
}
