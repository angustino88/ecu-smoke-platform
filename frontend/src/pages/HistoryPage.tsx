import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { e, get, type History } from '../api'
import { useApp } from '../data'
import { link } from '../router'
import { changes } from './logic'
import { Empty, Failure, Icon, LABEL, Page, Time } from '../ui'

export function HistoryPage() {
  const { project } = useApp()
  const { data, error } = useQuery({ queryKey: ['history', project], queryFn: () => get<History>(`/projects/${e(project)}/history?runs=30`), refetchInterval: 30_000 })
  const [filter, setFilter] = useState('')
  const bad = (t: History['tests'][number]) => Object.values(t.verdicts).some((v) => v === 'failed' || v === 'error')
  const shown = data?.tests.filter((t) => (filter === 'bad' ? bad(t) : filter === 'unstable' ? changes(t, data.runs) > 0 : true))
  return <Page title="History">
    <Failure error={error} />
    {data && !data.runs.length && <Empty>No pipeline has ended yet.</Empty>}
    {data && data.runs.length > 0 && <>
      <div className="filters">
        <select aria-label="Tests" value={filter} onChange={(event) => setFilter(event.target.value)}>
          <option value="">All tests</option><option value="bad">With a failure</option><option value="unstable">Different results with the same build</option>
        </select>
        <span className="legend">{(['passed', 'failed', 'error', 'not set up', 'not run'] as const).map((v) => <span key={v}><Icon state={v} />{LABEL[v]}</span>)}</span>
      </div>
      <div className="scroll"><table className="matrix">
        <thead><tr><th>Test</th>{data.runs.map((r) => <th key={r.id}><a href={link('runs', r.id)} title={new Date(r.at).toLocaleString()}>{r.id}<small>{r.build || <Time at={r.at} />}</small></a></th>)}</tr></thead>
        <tbody>{shown!.map((t) => <tr key={t.key}>
          <th scope="row"><a href={link('tests', t.key.replace(/\[.*/, ''))}>{t.key}</a><small>{t.title}</small></th>
          {data.runs.map((r) => {
            const verdict = t.verdicts[r.id]
            return <td key={r.id} className={verdict?.replaceAll(' ', '-')} title={verdict && `${t.key}, run ${r.id}, build ${r.build || 'unknown'}: ${LABEL[verdict]}`}>{verdict && <a href={link('runs', r.id)}><Icon state={verdict} /></a>}</td>
          })}
        </tr>)}</tbody>
      </table></div>
    </>}
  </Page>
}
