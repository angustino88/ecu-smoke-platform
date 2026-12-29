import { useQuery } from '@tanstack/react-query'
import {
  Check, ChevronsUpDown, CircuitBoard, FileCheck2, FlaskConical, Gauge, Keyboard, LogOut, Menu as MenuIcon, Monitor, Moon, Package, Play, Search, Settings, SlidersHorizontal, Sun, Table2, Workflow, type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { get, type Projects, type Question, type User } from '../api'
import { App, useBenches } from '../data'
import { BenchesPage } from '../pages/BenchesPage'
import { BuildsPage } from '../pages/BuildsPage'
import { CoveragePage } from '../pages/CoveragePage'
import { DataPage } from '../pages/DataPage'
import { HistoryPage } from '../pages/HistoryPage'
import { openQuestions } from '../pages/live'
import { OverviewPage } from '../pages/OverviewPage'
import { PipelinePage } from '../pages/PipelinePage'
import { PipelinesPage } from '../pages/PipelinesPage'
import { Ask, RunPage } from '../pages/RunPage'
import { RunsPage } from '../pages/RunsPage'
import { SettingsPage } from '../pages/SettingsPage'
import { TestPage } from '../pages/TestPage'
import { TestsPage } from '../pages/TestsPage'
import { askWith, go, inProject, runPath, useRoute } from '../router'
import { Dialog, Empty, Failure, IconButton, Loading, Menu, sure, useKeys, useNow } from '../ui'
import { Palette } from './Palette'

askWith(() => sure('Leave this page?', 'Your changes are not saved.', 'Leave without saving'))

interface Entry { key: string; title: string; icon: LucideIcon }
export const PAGES: { group: string; pages: Entry[] }[] = [
  { group: 'Results', pages: [
    { key: 'overview', title: 'Overview', icon: Gauge }, { key: 'runs', title: 'Runs', icon: Play }, { key: 'history', title: 'History', icon: Table2 }, { key: 'coverage', title: 'Requirements', icon: FileCheck2 },
  ] },
  { group: 'Test design', pages: [
    { key: 'tests', title: 'Tests', icon: FlaskConical }, { key: 'data', title: 'Project data', icon: SlidersHorizontal }, { key: 'pipelines', title: 'Pipelines', icon: Workflow }, { key: 'builds', title: 'Builds', icon: Package },
  ] },
]
const NOTHING: Projects = { projects: [], platform: { version: null, components: null }, problems: [], commit: '', synced_at: '' }

export function Shell({ user, dev, onLogout }: { user: User; dev: boolean; onLogout: () => void }) {
  const { parts } = useRoute()
  const { data: projects, error } = useQuery({ queryKey: ['projects'], queryFn: () => get<Projects>('/projects') })
  const [last, setLast] = useState(() => localStorage.getItem('project') ?? '')
  const [searching, setSearching] = useState(false)
  const [help, setHelp] = useState(false)
  const [open, setOpen] = useState(false)
  const named = parts[0] === 'projects' ? parts[1] ?? '' : ''
  const known = projects?.projects ?? []
  const wrong = Boolean(projects && named && !known.some((p) => p.name === named))
  const project = named || (known.find((p) => p.name === last) ?? known[0])?.name || ''
  const page = named ? parts[2] ?? 'overview' : parts[0] ?? ''
  const rest = named ? parts.slice(3) : parts.slice(1)
  const title = known.find((p) => p.name === project)?.title ?? project

  useEffect(() => { if (named && !wrong) { localStorage.setItem('project', named); setLast(named) } }, [named, wrong])
  useEffect(() => { if (!parts.length && project) void go(inProject(project, 'overview'), { replace: true }) }, [parts.length, project])
  useEffect(() => setOpen(false), [parts.join('/')])
  useEffect(() => {
    const press = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearching(true) } }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  useKeys({ '/': () => setSearching(true), '?': () => setHelp(true) })

  const entry = ({ key, title: name, icon: Shape }: Entry, to: string) => (
    <a key={key} href={to} aria-current={page === key ? 'page' : undefined}><Shape aria-hidden />{name}</a>
  )
  return <App value={{ user, project, projects: projects ?? NOTHING }}>
    <div className="top"><IconButton name="Menu" onClick={() => setOpen(true)}><MenuIcon /></IconButton><span className="brand"><img src="/icon.svg" alt="" />ECU Smoke Test</span></div>
    <div className="shell">
      {open && <button className="menu-back" aria-label="Close the menu" onClick={() => setOpen(false)} />}
      <aside className={`side ${open ? 'open' : ''}`}>
        <a className="brand" href="/"><img src="/icon.svg" alt="" />ECU Smoke Test</a>
        <Menu align="start" items={known.map((p) => ({ name: p.title, about: p.name, checked: p.name === project, onSelect: () => void go(inProject(p.name, named ? page : 'overview')) }))}
          trigger={<button className="switch"><span><small>Project</small><br />{title}</span><ChevronsUpDown /></button>} />
        <button className="find" onClick={() => setSearching(true)}><Search /><span>Search</span><kbd>Ctrl K</kbd></button>
        <nav aria-label="Pages">
          {project && PAGES.map(({ group, pages }) => <div key={group}><h2>{group}</h2>{pages.map((p) => entry(p, inProject(project, p.key)))}</div>)}
          <h2>Lab</h2>
          {entry({ key: 'benches', title: 'Benches', icon: CircuitBoard }, '/benches')}
          {user.role === 'admin' && entry({ key: 'settings', title: 'Settings', icon: Settings }, '/settings')}
        </nav>
        <Lab />
        <Person user={user} dev={dev} onHelp={() => setHelp(true)} onLogout={onLogout} />
      </aside>
      <main className="content">
        <Questions here={page === 'runs' && !named ? Number(rest[0]) : 0} />
        {page === 'settings' && user.role === 'admin' ? <SettingsPage />
          : page === 'benches' ? <BenchesPage />
          : page === 'runs' && !named && rest[0] ? <RunPage key={rest[0]} id={Number(rest[0])} />
          : !projects ? (error ? <Failure error={error} /> : <Loading />)
          : !project ? <Empty icon={<FlaskConical />} title="There is no project yet">Projects are folders in the assets repository. An administrator loads them on the page Settings.</Empty>
          : wrong ? <Empty title="This project does not exist" action={<a className="button" href="/">Go to the overview</a>}>Maybe it was renamed, or the link is old.</Empty>
          : page === 'overview' ? <OverviewPage key={project} />
          : page === 'runs' ? <RunsPage key={project} />
          : page === 'pipelines' ? (rest[0] ? <PipelinePage id={rest[0]} /> : <PipelinesPage />)
          : page === 'tests' ? (rest[0] ? <TestPage key={`${project}/${rest[0]}`} id={rest[0]} /> : <TestsPage key={project} />)
          : page === 'data' ? <DataPage />
          : page === 'builds' ? <BuildsPage />
          : page === 'history' ? <HistoryPage />
          : page === 'coverage' ? <CoveragePage />
          : parts.length > 0 && <Empty title="This page does not exist" action={<a className="button" href="/">Go to the overview</a>} />}
      </main>
    </div>
    {searching && <Palette onClose={() => setSearching(false)} />}
    {help && <Keys onClose={() => setHelp(false)} />}
  </App>
}

/** The state of the benches is always in view, because everything waits for them */
function Lab() {
  const benches = useBenches().data
  if (!benches?.length) return null
  return <nav className="lab" aria-label="State of the benches">{benches.slice(0, 6).map((b) => {
    const [tone, text] = !b.registered || !b.online ? ['off', 'offline'] : b.blocked ? ['warn', 'blocked'] : b.run ? ['busy', `run ${b.run.id}`] : ['good', 'free']
    return <a key={b.name} href={b.run ? runPath(b.run.id) : '/benches'}><i className={`dot ${tone}`} aria-hidden />{b.name}<small>{text}</small></a>
  })}</nav>
}

const ROLE = { viewer: 'Viewer', tester: 'Tester', admin: 'Administrator' }

function Person({ user, dev, onHelp, onLogout }: { user: User; dev: boolean; onHelp: () => void; onLogout: () => void }) {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? '')
  const use = (next: string) => {
    if (next) { document.documentElement.dataset.theme = next; localStorage.setItem('theme', next) } else { delete document.documentElement.dataset.theme; localStorage.removeItem('theme') }
    setTheme(next)
  }
  const initials = user.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
  return <div>
    <Menu align="start" items={[
      { name: 'Light', icon: <Sun />, checked: theme === 'light', onSelect: () => use('light') },
      { name: 'Dark', icon: <Moon />, checked: theme === 'dark', onSelect: () => use('dark') },
      { name: 'As the system', icon: <Monitor />, checked: !theme, onSelect: () => use('') },
      null,
      { name: 'Keys', icon: <Keyboard />, onSelect: onHelp },
      { name: 'Sign out', icon: <LogOut />, onSelect: onLogout },
    ]} trigger={<button className="who"><i aria-hidden>{initials}</i><span>{user.name}<small>{dev ? 'Test server' : ROLE[user.role]}</small></span><ChevronsUpDown /></button>} />
  </div>
}

const Keys = ({ onClose }: { onClose: () => void }) => <Dialog title="Keys" onClose={onClose}>
  <dl className="devices">
    {[['Ctrl K or /', 'Search for pages, tests, runs and builds'], ['Ctrl S', 'Save a test, a pipeline or the project data'], ['?', 'Show this list'], ['j and k', 'Next and previous test of a run'], ['f', 'Next failure of a run'], ['r', 'Review the failure'], ['← →', 'Move in a chart, Enter opens the run']].map(([key, text]) => <div key={key}><dt><code>{key}</code></dt><dd>{text}</dd></div>)}
  </dl>
  <footer><button className="button" onClick={onClose}><Check />Close</button></footer>
</Dialog>

/** A run waits for a person, so every page shows its question */
function Questions({ here }: { here: number }) {
  const { data } = useQuery({ queryKey: ['questions'], queryFn: () => get<Question[]>('/runs/questions'), refetchInterval: 3000, refetchIntervalInBackground: true })
  const now = useNow(Boolean(data?.length))
  const open = openQuestions(data ?? [], now)
  useEffect(() => { document.title = open.length ? '(!) A run asks you - ECU Smoke Test' : 'ECU Smoke Test' }, [open.length])
  return open.filter((q) => q.run !== here).map((q) => <Ask key={`${q.run}/${q.name}`} question={q} linked />)
}
