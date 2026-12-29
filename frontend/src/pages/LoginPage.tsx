import { useState } from 'react'
import { call, type AuthConfig, type User } from '../api'
import { Failure, Field, useAction } from '../ui'
import { startLogin } from './login'

export function LoginPage({ config, problem, onLogin }: { config: AuthConfig; problem: unknown; onLogin: (user: User) => void }) {
  const [name, setName] = useState('')
  const [role, setRole] = useState('admin')
  const { busy, error, act } = useAction()
  return <main className="login"><section>
    <img src="/icon.svg" alt="" />
    <div><h1>ECU Smoke Test</h1><p>Test runs, benches and results of your ECU software</p></div>
    {config.dev_login ? (
      <form onSubmit={(event) => { event.preventDefault(); void act(async () => onLogin(await call<User>('POST', '/auth/dev', { name, role }))) }}>
        <p className="note warn">This server is only for trying the tool. Everybody can sign in with any name.</p>
        <Field label="Name"><input autoFocus required maxLength={60} value={name} onChange={(event) => setName(event.target.value)} /></Field>
        <Field label="Role">
          <select value={role} onChange={(event) => setRole(event.target.value)}><option value="viewer">Viewer</option><option value="tester">Tester</option><option value="admin">Administrator</option></select>
        </Field>
        <button className="button main" disabled={busy}>Sign in</button>
      </form>
    ) : <button className="button main" disabled={busy} onClick={() => void act(() => startLogin(config))}>Sign in with Microsoft</button>}
    <Failure error={error ?? problem} />
  </section></main>
}
