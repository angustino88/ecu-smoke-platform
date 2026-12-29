import { useQuery } from '@tanstack/react-query'
import { Table2 } from 'lucide-react'
import { e, get, type History } from '../api'
import { useApp } from '../data'
import { runPath, testPath, useQueryState } from '../router'
import { Choice, Empty, Failure, LABEL, Loading, Page, Panel, percent, SearchBox, StateIcon } from '../ui'
import { changes, passedOf } from './logic'

/** Tests down, runs across: one look shows if a problem is new, constant or comes and goes */
export function HistoryPage() {
  const { project } = useApp()
  const [query, setQuery] = useQueryState()
  const { data, error } = useQuery({ queryKey: ['history', project], queryFn: () => get<History>(`/projects/${e(project)}/history?runs=30`), refetchInterval: 30_000 })
  const bad = (t: History['tests'][number]) => Object.values(t.verdicts).some((v) => v === 'failed' || v === 'error')
  const show = query.get('show') ?? ''
  const search = (query.get('q') ?? '').toLowerCase()
  const found = data?.tests.filter((t) => `${t.key} ${t.title}`.toLowerCase().includes(search)) ?? []
  const unstable = (t: History['tests'][number]) => changes(t, data!.runs) > 0
  const shown = found.filter((t) => (show === 'failed' ? bad(t) : show === 'unstable' ? unstable(t) : true))
  const most = Math.max(1, ...(data?.runs.map((r) => found.filter((t) => t.verdicts[r.id] === 'failed' || t.verdicts[r.id] === 'error').length) ?? []))
  return <Page title="History" about="Each test in the last 30 runs of pipelines">
    <Failure error={error} />
    <div className="filters">
      <SearchBox value={query.get('q') ?? ''} onChange={(q) => setQuery({ q })} placeholder="Search tests" />
      <Choice label="Tests" value={show} onChange={(next) => setQuery({ show: next })} options={[
        { key: '', title: 'All', count: found.length }, { key: 'failed', title: 'With a failure', count: found.filter(bad).length }, { key: 'unstable', title: 'Unstable with the same build', count: data ? found.filter(unstable).length : 0 },
      ]} />
      <span className="legend end">{(['passed', 'failed', 'error', 'not set up', 'not run'] as const).map((v) => <span key={v}><StateIcon state={v} quiet />{LABEL[v]}</span>)}</span>
    </div>
    <Panel flush>{!data ? !error && <Loading rows={12} /> : !data.runs.length ? <Empty icon={<Table2 />} title="No pipeline has ended yet">After the first run each test has a row here.</Empty> : !shown.length ? <Empty title="No test fits">That is good news if you look for failures.</Empty>
      : <div className="scroll" ref={(box) => { if (box && !box.dataset.shown) { box.dataset.shown = 'yes'; box.scrollLeft = box.scrollWidth } }} tabIndex={0} role="region" aria-label="Results by run"><table className="matrix">
        <thead><tr><th style={{ textAlign: 'left', paddingLeft: 16 }}>Test</th>{data.runs.map((r) => <th key={r.id}><a href={runPath(r.id)} title={new Date(r.at).toLocaleString()}>#{r.id} {r.build}</a></th>)}<th className="total">Passed</th></tr>
          <tr className="each"><th scope="row">Failed tests in the run</th>{data.runs.map((r) => {
            const bad = found.filter((t) => t.verdicts[r.id] === 'failed' || t.verdicts[r.id] === 'error').length
            return <td key={r.id} title={`Run ${r.id}: ${bad} failed`}><span>{bad || ''}<i style={{ height: `${(bad / most) * 34}px` }} /></span></td>
          })}<td /></tr></thead>
        <tbody>{shown.map((t) => <tr key={t.key}>
          <th scope="row"><a href={`${testPath(project, t.key.replace(/\[.*/, ''))}?tab=history`}><code>{t.key}</code></a><small>{t.title}</small></th>
          {data.runs.map((r) => {
            const verdict = t.verdicts[r.id]
            return <td key={r.id} title={verdict && `${t.key}, run ${r.id}, build ${r.build || 'unknown'}: ${LABEL[verdict]}`}>{verdict && <a href={`${runPath(r.id)}?q=${e(t.key)}`} tabIndex={-1}><StateIcon state={verdict} /></a>}</td>
          })}
          <Total test={t} />
        </tr>)}</tbody>
      </table></div>}</Panel>
  </Page>
}

function Total({ test }: { test: History['tests'][number] }) {
  const share = passedOf(test)
  return <td className="total">{share !== null && <span className="share"><span className="track" aria-hidden><i className={share === 1 ? 'good' : share > 0.8 ? 'warn' : 'bad'} style={{ width: `${share * 100}%` }} /></span><span className="num">{percent(share)}</span></span>}</td>
}
