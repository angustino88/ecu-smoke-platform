import { useQuery, useQueryClient } from '@tanstack/react-query'
import { call, get, type Assets, type AuditEntry, type Person, type Role } from '../api'
import { RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { useApp, useReload } from '../data'
import { useQueryState } from '../router'
import { Failure, Loading, Note, Page, Panel, SearchBox, Table, Tabs, Time, toast, useAction } from '../ui'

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
  const [query, setQuery] = useQueryState()
  const [search, setSearch] = useState('')
  const tab = query.get('tab') ?? 'assets'
  const load = () => void act(async () => { await call('POST', '/admin/assets'); await client.invalidateQueries(); toast('The newest state of Git is loaded') })
  const entries = audit.data?.filter((a) => `${a.who} ${a.action} ${a.target}`.toLowerCase().includes(search.toLowerCase()))
  return <Page title="Settings">
    <Failure error={error ?? assets.error ?? people.error ?? audit.error} />
    <Tabs value={tab} onChange={(next) => setQuery({ tab: next === 'assets' ? null : next })} items={[{ key: 'assets', title: 'Tests from Git' }, { key: 'people', title: 'People', count: people.data?.length }, { key: 'log', title: 'Log' }]}>
      {tab === 'assets' && <Panel title="Tests, projects and benches" about="They are files in a Git repository" actions={<button className="button" disabled={busy} onClick={load}><RefreshCw />{busy ? 'Loading…' : 'Load from Git'}</button>}>
        <div className="stack">
          <dl className="devices">
            <div><dt>Repository</dt><dd><code>{assets.data?.repository || 'ASSETS_REPOSITORY is not set'}</code></dd></div>
            <div><dt>Branch</dt><dd><code>{assets.data?.branch}</code></dd></div>
            {newest && <div><dt>Loaded</dt><dd><code>{newest.commit.slice(0, 8)}</code> {newest.message}, <Time at={newest.synced_at} /></dd></div>}
          </dl>
          {newest?.problems.map((problem) => <Note key={problem} tone="bad">{problem}</Note>)}
          <p className="soft">Runs that wait keep the version with which they were started.</p>
        </div>
      </Panel>}
      {tab === 'people' && <Panel about="Viewer: looks at everything. Tester: also starts runs, reviews failures and edits tests, pipelines and data. Administrator: also agents, people and this page." title="People" flush>
        {!people.data ? <Loading /> : <Table label="People" rows={people.data} rowKey={(p) => p.id} columns={[
          { key: 'name', title: 'Name', sort: (p) => p.name, cell: (p) => <span className="name">{p.name}</span> },
          { key: 'account', title: 'Account', kind: 'wide', sort: (p) => p.username, cell: (p) => p.username },
          { key: 'role', title: 'Role', cell: (p) => <select aria-label={`Role of ${p.name}`} disabled={busy || p.id === user.id} value={p.role} onChange={(event) => void change(p, { role: event.target.value as Role })}><option value="viewer">Viewer</option><option value="tester">Tester</option><option value="admin">Administrator</option></select> },
          { key: 'last', title: 'Last sign-in', kind: 'tight', sort: (p) => p.last_login_at, cell: (p) => <Time at={p.last_login_at} /> },
          { key: 'active', title: 'Access', kind: 'tight', cell: (p) => <label className="check"><input type="checkbox" disabled={busy || p.id === user.id} checked={p.active} onChange={(event) => void change(p, { active: event.target.checked })} />Can sign in</label> },
        ]} />}
      </Panel>}
      {tab === 'log' && <div className="stack"><div className="filters"><SearchBox value={search} onChange={setSearch} placeholder="Search person or action" wait={0} /></div><Panel title="What people have done" flush>
        {!entries ? <Loading /> : <Table label="Log" rows={entries.map((a, id) => ({ ...a, id }))} rowKey={(a) => a.id} page={25} columns={[
          { key: 'at', title: 'When', kind: 'tight', cell: (a) => <Time at={a.at} /> }, { key: 'who', title: 'Who', kind: 'tight', cell: (a) => a.who }, { key: 'action', title: 'Action', kind: 'tight', cell: (a) => a.action }, { key: 'target', title: 'What', kind: 'wide', cell: (a) => a.target },
        ]} />}
      </Panel></div>}
    </Tabs>
  </Page>
}
