import { useQuery } from '@tanstack/react-query'
import {
  Check, ChevronsUpDown, FileCheck2, FlaskConical, Gauge, Keyboard, LogOut, Menu as MenuIcon, Monitor, Moon, Package, PanelLeftClose, PanelLeftOpen, Play, Search, Settings, SlidersHorizontal, Sun, Table2, Workflow, type LucideIcon,
} from 'lucide-react'
import { useEffect, useState, type ReactElement } from 'react'
import { get, type Projects, type Question, type User } from '../api'
import { App, useActivity } from '../data'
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
import { askWith, go, inProject, useRoute } from '../router'
import { Dialog, Empty, Failure, IconButton, Loading, Menu, sure, Tip, useKeys, useNow } from '../ui'
import { Lab } from './Lab'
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
  const [narrow, setNarrow] = useState(() => localStorage.getItem('menu') === 'narrow')
  const past = useActivity('24').data?.benches ?? {}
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
  const fold = () => { localStorage.setItem('menu', narrow ? 'wide' : 'narrow'); setNarrow(!narrow) }
  useKeys({ '/': () => setSearching(true), '?': () => setHelp(true), m: fold })

  const running = Object.values(past).flat().filter((r) => r.state === 'running' && r.project === project).length
  /** The narrow menu has only icons, so each says its name when the pointer is over it */
  const hint = (name: string, child: ReactElement) => (narrow ? <Tip key={name} side="right" text={name}>{child}</Tip> : child)
  return <App value={{ user, project, projects: projects ?? NOTHING }}>
    <div className="top"><IconButton name="Menu" onClick={() => setOpen(true)}><MenuIcon /></IconButton><span className="brand"><img src="/icon.svg" alt="" />ECU Smoke Test</span><IconButton name="Search" onClick={() => setSearching(true)}><Search /></IconButton></div>
    <div className={`shell ${narrow ? 'narrow' : ''}`}>
      {open && <button className="menu-back" aria-label="Close the menu" onClick={() => setOpen(false)} />}
      <aside className={`side ${open ? 'open' : ''}`} onClick={(event) => { if ((event.target as Element).closest('a')) setOpen(false) }}>
        <div className="side-head">
          <a className="brand" href="/"><img src="/icon.svg" alt="" /><span className="word">ECU Smoke Test</span></a>
          <IconButton name={narrow ? 'Wide menu' : 'Narrow menu'} onClick={fold}>{narrow ? <PanelLeftOpen /> : <PanelLeftClose />}</IconButton>
        </div>
        <Menu align="start" items={known.map((p) => ({ name: p.title, about: p.name, checked: p.name === project, onSelect: () => void go(inProject(p.name, named ? page : 'overview')) }))}
          trigger={<button className="switch" title={narrow ? title : undefined}><i className="initials" aria-hidden>{initials(title)}</i><span className="word"><small>Project</small><br />{title}</span><ChevronsUpDown className="word" /></button>} />
        {hint('Search', <button className="find" onClick={() => setSearching(true)}><Search /><span className="word">Search</span><kbd className="word">Ctrl K</kbd></button>)}
        <nav className="pages" aria-label="Pages">
          {project && PAGES.map(({ group, pages }) => <div key={group}><h2><span className="word">{group}</span></h2>{pages.map(({ key, title: name, icon: Shape }) => hint(name,
            <a key={key} href={inProject(project, key)} aria-current={page === key ? 'page' : undefined}><Shape aria-hidden /><span className="word">{name}</span>{key === 'runs' && running > 0 && <span className="count">{running}<span className="word"> running</span></span>}</a>))}</div>)}
        </nav>
        <Lab here={page === 'benches'} />
        <div className="side-foot">
          <Person user={user} dev={dev} onHelp={() => setHelp(true)} onLogout={onLogout} />
          {user.role === 'admin' && <Tip text="Settings"><a className="icon-button" href="/settings" aria-label="Settings" aria-current={page === 'settings' ? 'page' : undefined}><Settings /></a></Tip>}
        </div>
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

const initials = (name: string) => name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
const ROLE = { viewer: 'Viewer', tester: 'Tester', admin: 'Administrator' }

function Person({ user, dev, onHelp, onLogout }: { user: User; dev: boolean; onHelp: () => void; onLogout: () => void }) {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? '')
  const use = (next: string) => {
    if (next) { document.documentElement.dataset.theme = next; localStorage.setItem('theme', next) } else { delete document.documentElement.dataset.theme; localStorage.removeItem('theme') }
    setTheme(next)
  }
  return <Menu align="start" items={[
      { name: 'Light', icon: <Sun />, checked: theme === 'light', onSelect: () => use('light') },
      { name: 'Dark', icon: <Moon />, checked: theme === 'dark', onSelect: () => use('dark') },
      { name: 'As the system', icon: <Monitor />, checked: !theme, onSelect: () => use('') },
      null,
      { name: 'Keys', icon: <Keyboard />, onSelect: onHelp },
      { name: 'Sign out', icon: <LogOut />, onSelect: onLogout },
    ]} trigger={<button className="who"><i className="initials" aria-hidden>{initials(user.name)}</i><span className="word">{user.name}<small>{dev ? 'Test server' : ROLE[user.role]}</small></span><ChevronsUpDown className="word" /></button>} />
}

const Keys = ({ onClose }: { onClose: () => void }) => <Dialog title="Keys" onClose={onClose}>
  <dl className="devices">
    {[['Ctrl K or /', 'Search for pages, tests, runs and builds'], ['Ctrl S', 'Save a test, a pipeline or the project data'], ['m', 'Make the menu narrow or wide'], ['?', 'Show this list'], ['j and k', 'Next and previous test of a run'], ['f', 'Next failure of a run'], ['r', 'Review the failure'], ['← →', 'Move in a chart, Enter opens the run']].map(([key, text]) => <div key={key}><dt><code>{key}</code></dt><dd>{text}</dd></div>)}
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
