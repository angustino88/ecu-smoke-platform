import { FileText, FlaskConical, Plus } from 'lucide-react'
import { e, type TestRow } from '../api'
import { PartsBar } from '../charts/figures'
import { useCanEdit, useApp, useLayers, useTests } from '../data'
import { testPath, useQueryState } from '../router'
import { Badge, Choice, Empty, Failure, Loading, Page, Panel, SearchBox, Table, Tag } from '../ui'
import { adjustedBy } from './layers'

export function TestsPage() {
  const { project } = useApp()
  const { layers, components: names, nameOf } = useLayers()
  const canEdit = useCanEdit()
  const { data, error } = useTests(project)
  const [query, setQuery] = useQueryState()
  const [search, component, level, status, layer, team] = ['q', 'component', 'level', 'state', 'from', 'team'].map((key) => query.get(key) ?? '') as [string, string, string, string, string, string]
  const adjusted = query.get('only') === 'adjusted'
  const words = search.toLowerCase().split(/\s+/)
  const fits = (t: TestRow) => words.every((w) => `${t.key} ${t.title}`.toLowerCase().includes(w)) && (!component || t.component === component) && (!level || t.level === level) && (!layer || t.layer === layer) && (!team || t.owner === team) && (!adjusted || t.adjusted.length > 0)
  const possible = data?.filter(fits)
  const shown = possible?.filter((t) => !status || t.status === status)
  const count = (value: string) => possible?.filter((t) => t.status === value).length ?? 0
  return <Page title="Tests" about="The shared tests of all layers, and those of this project. A test without its project data is not run"
    actions={<><a className="button" href={`/api/v1/projects/${e(project)}/specification`} target="_blank" rel="noreferrer"><FileText />Specification</a>{canEdit && <a className="button main" href={testPath(project, 'new')}><Plus />New test</a>}</>}>
    <Failure error={error} />
    {data && data.length > 0 && <div className="components" role="group" aria-label="Components">{[...new Set(data.map((t) => t.component))].map((c) => {
      const all = data.filter((t) => t.component === c)
      const of = (state: TestRow['status']) => all.filter((t) => t.status === state).length
      return <button key={c} className="tile" aria-pressed={component === c} onClick={() => setQuery({ component: component === c ? null : c })}>
        <span>{names[c] ?? c}</span><strong>{of('ready')}<small> of {all.length} ready</small></strong>
        <PartsBar label={c} bare parts={[{ key: 'ready', name: 'Ready', count: of('ready'), tone: 'good' }, { key: 'invalid', name: 'Mistake', count: of('invalid'), tone: 'bad' }, { key: 'not', name: 'Not set up', count: of('not set up'), tone: 'none' }, { key: 'off', name: 'Switched off', count: of('skipped'), tone: 'none' }]} />
        <small>{[of('invalid') && `${of('invalid')} with a mistake`, of('not set up') && `${of('not set up')} not set up`, of('skipped') && `${of('skipped')} switched off`].filter(Boolean).join(', ') || 'Nothing is missing'}</small>
      </button>
    })}</div>}
    <div className="filters">
      <SearchBox value={search} onChange={(q) => setQuery({ q })} placeholder="Search ID or title" />
      <Choice label="State" value={status} onChange={(state) => setQuery({ state })} options={[
        { key: '', title: 'All' }, { key: 'ready', title: 'Ready', count: count('ready') }, { key: 'not set up', title: 'Not set up', count: count('not set up') }, { key: 'skipped', title: 'Switched off', count: count('skipped') }, { key: 'invalid', title: 'Mistake', count: count('invalid') },
      ]} />
      <select aria-label="Component" value={component} onChange={(event) => setQuery({ component: event.target.value })}>
        <option value="">All components</option>
        {[...new Set(data?.map((t) => t.component))].map((c) => <option key={c} value={c}>{names[c] ? `${c}, ${names[c]}` : c}</option>)}
      </select>
      <select aria-label="Level" value={level} onChange={(event) => setQuery({ level: event.target.value })}><option value="">Smoke and full</option><option value="smoke">Only smoke</option><option value="full">Only full</option></select>
      <select aria-label="From" value={layer} onChange={(event) => setQuery({ from: event.target.value })}><option value="">From all layers</option>{[...layers.map((l) => [l.key, l.name]), ['project', 'This project'], ['web', 'This web page']].filter(([key]) => key === layer || data?.some((t) => t.layer === key)).map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select>
      <select aria-label="Owner" value={team} onChange={(event) => setQuery({ team: event.target.value })}><option value="">All owners</option>{[...new Set(data?.map((t) => t.owner).filter(Boolean))].toSorted().map((name) => <option key={name}>{name}</option>)}</select>
      {(adjusted || data?.some((t) => t.adjusted.length > 0)) && <label className="check"><input type="checkbox" checked={adjusted} onChange={(event) => setQuery({ only: event.target.checked ? 'adjusted' : null })} />Adjusted</label>}
      <span className="end">{shown?.length} of {data?.length}</span>
    </div>
    <Panel flush>
      {!shown ? !error && <Loading rows={12} /> : !shown.length ? <Empty icon={<FlaskConical />} title="No test fits">Take a filter away to see more.</Empty>
        : <Table label="Tests" rows={shown} rowKey={(t) => t.key} href={(t) => testPath(project, t.id)} columns={[
          { key: 'key', title: 'Test', kind: 'tight', sort: (t) => t.key, cell: (t) => <a href={testPath(project, t.id)}><code>{t.key}</code></a> },
          { key: 'title', title: 'Title', kind: 'wide', sort: (t) => t.title, cell: (t) => <>{t.title}{t.reason && <small>{t.reason}</small>}{t.adjusted.map((text) => <small key={text}>{adjustedBy(text, nameOf).who}: {adjustedBy(text, nameOf).reason}</small>)}</> },
          { key: 'component', title: 'Component', kind: 'tight', sort: (t) => t.component, cell: (t) => names[t.component] ?? t.component },
          { key: 'level', title: 'Level', kind: 'tight', sort: (t) => t.level, cell: (t) => (t.level === 'smoke' ? <Tag tone="busy">Smoke</Tag> : <Tag>Full</Tag>) },
          { key: 'from', title: 'From', kind: 'tight', sort: (t) => nameOf(t.layer), cell: (t) => <>{nameOf(t.layer)}{t.owner && <small>{t.owner}</small>}</> },
          { key: 'state', title: 'State', kind: 'tight', sort: (t) => t.status, cell: (t) => <Badge state={t.status} /> },
        ]} />}
    </Panel>
  </Page>
}
