import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type TestRow } from '../api'
import { useApp, useCanEdit } from '../data'
import { link } from '../router'
import { Badge, Empty, Failure, Page } from '../ui'

export const ORIGIN = { platform: 'Platform', file: 'Project file', web: 'Web page' }

export function TestsPage() {
  const { project, projects } = useApp()
  const canEdit = useCanEdit()
  const { data, error } = useQuery({ queryKey: ['tests', project], queryFn: () => get<TestRow[]>(`/projects/${e(project)}/tests`) })
  const [search, setSearch] = useState('')
  const [component, setComponent] = useState('')
  const [status, setStatus] = useState('')
  const [level, setLevel] = useState('')
  const names = projects.platform.components ?? {}
  const shown = data?.filter((t) =>
    `${t.key} ${t.title}`.toLowerCase().includes(search.toLowerCase()) &&
    (!component || t.component === component) && (!status || t.status === status) && (!level || t.level === level))
  const count = (value: string) => data?.filter((t) => t.status === value).length ?? 0
  return <Page title="Tests" actions={canEdit && <a className="button main" href={link('tests', 'new')}>New test</a>}>
    <Failure error={error} />
    <div className="filters">
      <input type="search" placeholder="Search" aria-label="Search" value={search} onChange={(event) => setSearch(event.target.value)} />
      <select aria-label="Component" value={component} onChange={(event) => setComponent(event.target.value)}>
        <option value="">All components</option>
        {[...new Set(data?.map((t) => t.component))].map((c) => <option key={c} value={c}>{names[c] ? `${c}, ${names[c]}` : c}</option>)}
      </select>
      <select aria-label="Level" value={level} onChange={(event) => setLevel(event.target.value)}><option value="">Smoke and full</option><option value="smoke">Only smoke</option><option value="full">Only full</option></select>
      <select aria-label="State" value={status} onChange={(event) => setStatus(event.target.value)}>
        <option value="">Every state</option>
        <option value="ready">Ready ({count('ready')})</option><option value="not set up">Not set up ({count('not set up')})</option><option value="skipped">Switched off ({count('skipped')})</option><option value="invalid">Mistake ({count('invalid')})</option>
      </select>
      <span className="hint">{shown?.length} of {data?.length}</span>
    </div>
    {shown && !shown.length && <Empty>No test fits.</Empty>}
    {shown && shown.length > 0 && <table>
      <thead><tr><th>Test</th><th>Title</th><th>Level</th><th>From</th><th>State</th></tr></thead>
      <tbody>{shown.map((t) => (
        <tr key={t.key}>
          <td><a href={link('tests', t.id)}>{t.key}</a></td><td className="wide">{t.title}{t.reason && <small>{t.reason}</small>}</td>
          <td>{t.level === 'smoke' ? 'Smoke' : 'Full'}</td><td>{ORIGIN[t.origin!]}</td><td><Badge state={t.status} /></td>
        </tr>
      ))}</tbody>
    </table>}
  </Page>
}
