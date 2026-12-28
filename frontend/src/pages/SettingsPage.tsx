import { useQuery, useQueryClient } from '@tanstack/react-query'
import { call, get, type Assets, type AuditEntry, type Person, type Role } from '../api'
import { useApp, useReload } from '../data'
import { Failure, Page, Time, useAction } from '../ui'

export function SettingsPage() {
  const { user } = useApp()
  const client = useQueryClient()
  const reload = useReload()
  const assets = useQuery({ queryKey: ['assets'], queryFn: () => get<Assets>('/admin/assets') })
  const people = useQuery({ queryKey: ['people'], queryFn: () => get<Person[]>('/admin/people') })
  const audit = useQuery({ queryKey: ['audit'], queryFn: () => get<AuditEntry[]>('/admin/audit') })
  const { busy, error, act } = useAction()
  const change = (person: Person, next: Partial<Pick<Person, 'role' | 'active'>>) =>
    act(async () => { await call('PUT', `/admin/people/${person.id}`, { role: person.role, active: person.active, ...next }); await reload('people', 'audit') })
  const newest = assets.data?.snapshots[0]
  return <Page title="Settings">
    <Failure error={error ?? assets.error ?? people.error ?? audit.error} />
    <h2>Tests, projects and benches</h2>
    <p className="hint">They are files in a Git repository: <code>{assets.data?.repository || 'ASSETS_REPOSITORY is not set'}</code>, branch <code>{assets.data?.branch}</code>.</p>
    {newest && <p>Newest: <code>{newest.commit.slice(0, 8)}</code> {newest.message}, loaded <Time at={newest.synced_at} />. Runs that wait keep the version with which they were started.</p>}
    {newest?.problems.map((problem) => <p key={problem} className="failure">{problem}</p>)}
    <button disabled={busy} onClick={() => void act(async () => { await call('POST', '/admin/assets'); await client.invalidateQueries() })}>{busy ? 'Loading…' : 'Load from Git'}</button>
    <h2>People</h2>
    <table>
      <thead><tr><th>Name</th><th>Account</th><th>Role</th><th>Last sign-in</th><th>Access</th></tr></thead>
      <tbody>{people.data?.map((p) => <tr key={p.id}>
        <td>{p.name}</td><td className="wide">{p.username}</td>
        <td><select aria-label={`Role of ${p.name}`} disabled={busy || p.id === user.id} value={p.role} onChange={(event) => void change(p, { role: event.target.value as Role })}><option value="viewer">Viewer</option><option value="tester">Tester</option><option value="admin">Administrator</option></select></td>
        <td><Time at={p.last_login_at} /></td>
        <td><label className="check"><input type="checkbox" disabled={busy || p.id === user.id} checked={p.active} onChange={(event) => void change(p, { active: event.target.checked })} />Can sign in</label></td>
      </tr>)}</tbody>
    </table>
    <p className="hint">Viewer: looks at everything. Tester: also starts runs and edits tests, pipelines and data. Administrator: also agents, people and this page.</p>
    <h2>What people have done</h2>
    <div className="scroll low"><table><tbody>{audit.data?.map((a, index) => <tr key={index}><td><Time at={a.at} /></td><td>{a.who}</td><td>{a.action}</td><td className="wide">{a.target}</td></tr>)}</tbody></table></div>
  </Page>
}
