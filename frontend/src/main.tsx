import '@fontsource/barlow-semi-condensed/400.css'
import '@fontsource/barlow-semi-condensed/500.css'
import '@fontsource/barlow-semi-condensed/600.css'
import './styles.css'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ApiError, call, get, type AuthConfig, type Projects, type Question, type User } from './api'
import { App } from './data'
import { BenchesPage } from './pages/BenchesPage'
import { BuildsPage } from './pages/BuildsPage'
import { DataPage } from './pages/DataPage'
import { HistoryPage } from './pages/HistoryPage'
import { finishLogin } from './pages/login'
import { LoginPage } from './pages/LoginPage'
import { PipelinePage } from './pages/PipelinePage'
import { PipelinesPage } from './pages/PipelinesPage'
import { Ask, RunPage } from './pages/RunPage'
import { RunsPage } from './pages/RunsPage'
import { SettingsPage } from './pages/SettingsPage'
import { TestPage } from './pages/TestPage'
import { TestsPage } from './pages/TestsPage'
import { link, useRoute } from './router'
import { Empty, Failure, useNow } from './ui'
import { openQuestions } from './pages/live'

const client = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2 } },
})

function Start() {
  const [user, setUser] = useState<User | null>(null)
  const [config, setConfig] = useState<AuthConfig | null>(null)
  const [problem, setProblem] = useState<unknown>(null)
  useEffect(() => {
    const end = () => { client.clear(); setUser(null) }
    addEventListener('session-ended', end)
    void (async () => {
      try {
        const found = await get<AuthConfig>('/auth/config')
        setUser((await finishLogin(found).catch((error: unknown) => { setProblem(error); return null })) ?? (await get<User>('/auth/me').catch(() => null)))
        setConfig(found)
      } catch (error) { setProblem(error) }
    })()
    return () => removeEventListener('session-ended', end)
  }, [])
  if (!config) return <Failure error={problem} />
  if (!user) return <LoginPage config={config} problem={problem} onLogin={(next) => { setProblem(null); setUser(next) }} />
  return <Shell user={user} dev={config.dev_login} onLogout={() => { void call('POST', '/auth/logout').finally(() => { client.clear(); setUser(null) }) }} />
}

const PAGES: [string, string][] = [
  ['runs', 'Runs'], ['pipelines', 'Pipelines'], ['tests', 'Tests'], ['data', 'Project data'], ['builds', 'Builds'], ['history', 'History'], ['benches', 'Benches'],
]

function Shell({ user, dev, onLogout }: { user: User; dev: boolean; onLogout: () => void }) {
  const route = useRoute()
  const { data: projects, error } = useQuery({ queryKey: ['projects'], queryFn: () => get<Projects>('/projects') })
  const [chosen, setChosen] = useState(() => localStorage.getItem('project') ?? '')
  const project = projects?.projects.find((p) => p.name === chosen)?.name ?? projects?.projects[0]?.name ?? ''
  const page = route[0] || 'runs'
  const pages = user.role === 'admin' ? [...PAGES, ['settings', 'Settings'] as [string, string]] : PAGES
  const nothing: Projects = { projects: [], platform: { version: null, components: null }, problems: [], commit: '', synced_at: '' }
  return <App value={{ user, project, projects: projects ?? nothing }}>
    <aside>
      <a className="brand" href={link('runs')}><img src="/icon.svg" alt="" width="28" height="28" />ECU Smoke Test</a>
      <label className="project">Project
        <select value={project} onChange={(event) => { localStorage.setItem('project', event.target.value); setChosen(event.target.value); location.hash = link(page) }}>
          {projects?.projects.map((p) => <option key={p.name} value={p.name}>{p.title}</option>)}
        </select>
      </label>
      <nav aria-label="Pages">{pages.map(([key, title]) => <a key={key} href={link(key)} aria-current={page === key ? 'page' : undefined}>{title}</a>)}</nav>
      <footer>
        {dev && <p className="dev">Test server: everybody can sign in</p>}
        <span>{user.name}</span><button className="plain" onClick={onLogout}>Sign out</button>
      </footer>
    </aside>
    <main>
      <Questions here={page === 'runs' ? Number(route[1]) : 0} />
      {page === 'settings' && user.role === 'admin' ? <SettingsPage />
        : page === 'benches' ? (projects ? <BenchesPage /> : <Failure error={error} />)
        : !projects ? <Failure error={error} />
        : !project ? <Empty>There is no project yet. Projects are folders in the assets repository.</Empty>
        : page === 'runs' ? (route[1] ? <RunPage id={Number(route[1])} /> : <RunsPage />)
        : page === 'pipelines' ? (route[1] ? <PipelinePage id={route[1]} /> : <PipelinesPage />)
        : page === 'tests' ? (route[1] ? <TestPage key={route.join('/')} id={route[1]} copyOf={route[2]} /> : <TestsPage />)
        : page === 'data' ? <DataPage />
        : page === 'builds' ? <BuildsPage />
        : page === 'history' ? <HistoryPage />
        : <Empty>This page does not exist.</Empty>}
    </main>
  </App>
}

/** A run waits for a person, so every page shows its question */
function Questions({ here }: { here: number }) {
  const { data } = useQuery({ queryKey: ['questions'], queryFn: () => get<Question[]>('/runs/questions'), refetchInterval: 3000, refetchIntervalInBackground: true })
  const now = useNow(Boolean(data?.length))
  const open = openQuestions(data ?? [], now)
  useEffect(() => { document.title = open.length ? '(!) A run asks you - ECU Smoke Test' : 'ECU Smoke Test' }, [open.length])
  return open.filter((q) => q.run !== here).map((q) => <Ask key={`${q.run}/${q.name}`} question={q} linked />)
}

createRoot(document.getElementById('root')!).render(<StrictMode><QueryClientProvider client={client}><Start /></QueryClientProvider></StrictMode>)
