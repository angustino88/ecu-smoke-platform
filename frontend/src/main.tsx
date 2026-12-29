import '@fontsource-variable/ibm-plex-sans/wght.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import './styles.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ApiError, call, get, type AuthConfig, type User } from './api'
import { finishLogin } from './pages/login'
import { LoginPage } from './pages/LoginPage'
import { Shell } from './shell/Shell'
import { Failure, Messages, TipProvider } from './ui'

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

createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={client}><TipProvider><Start /><Messages /></TipProvider></QueryClientProvider></StrictMode>,
)
