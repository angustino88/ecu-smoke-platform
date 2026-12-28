import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { State } from './api'

const SHAPES: Record<State, ReactNode> = {
  passed: <path d="m3.5 8.5 3 3 6-7" />,
  ready: <path d="m3.5 8.5 3 3 6-7" />,
  failed: <path d="m4 4 8 8m0-8-8 8" />,
  invalid: <path d="m4 4 8 8m0-8-8 8" />,
  error: <path d="M8 3v6m0 2.6v.9" />,
  canceled: <path d="M3.8 3.8 12.2 12.2M8 2a6 6 0 1 0 .01 0z" />,
  'not set up': <path d="M8 3a5 5 0 1 0 .01 0z" />,
  skipped: <path d="M3.5 8h9" />,
  'not run': <path d="M8 7.5v1" />,
  queued: <path d="M8 2.5a5.5 5.5 0 1 0 .01 0zM8 5v3.3l2.2 1.3" />,
  running: <path className="turning" d="M8 2.5A5.5 5.5 0 1 1 2.5 8" />,
}

export const LABEL: Record<State, string> = {
  passed: 'Passed', ready: 'Ready', failed: 'Failed', invalid: 'Mistake', error: 'Error', canceled: 'Canceled',
  'not set up': 'Not set up', skipped: 'Switched off', 'not run': 'Not run', queued: 'Waiting', running: 'Running',
}

/** Shape and color, so that nobody has to tell the colors apart */
export const Icon = ({ state }: { state: State }) => (
  <svg className={`icon ${state.replaceAll(' ', '-')}`} viewBox="0 0 16 16" role="img" aria-label={LABEL[state]}>{SHAPES[state]}</svg>
)

export const Badge = ({ state, children }: { state: State; children?: ReactNode }) => (
  <span className={`badge ${state.replaceAll(' ', '-')}`}><Icon state={state} />{children ?? LABEL[state]}</span>
)

export const Failure = ({ error }: { error: unknown }) =>
  error ? <p className="failure" role="alert">{(error as Error).message}</p> : null

export const Empty = ({ children }: { children: ReactNode }) => <div className="empty">{children}</div>

export function Page({ title, actions, children }: { title: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return <>
    <header className="page-head"><h1>{title}</h1><div className="actions">{actions}</div></header>
    {children}
  </>
}

export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return (
    <dialog ref={ref} className={wide ? 'wide' : ''} aria-label={title} onCancel={(event) => { event.preventDefault(); onClose() }}>
      <header><h2>{title}</h2><button className="plain" onClick={onClose} aria-label="Close">✕</button></header>
      {children}
    </dialog>
  )
}

export const Field = ({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) => (
  <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
)

/** Runs something and shows that it is busy, or what went wrong */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try { await work() } catch (problem) { setError(problem) } finally { setBusy(false) }
  }
  return { busy, error, act }
}

// ---- Times

/** Goes on once a second, for times on the page */
export function useNow(active = true): number {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [active])
  return now
}

export function duration(seconds: number): string {
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`
  if (seconds < 10) return `${seconds.toFixed(1)} s`
  const s = Math.round(seconds)
  if (s < 60) return `${s} s`
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60} s`
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`
}

export function Time({ at }: { at: string | null }) {
  if (!at) return null
  const date = new Date(at)
  const today = date.toDateString() === new Date().toDateString()
  const text = today
    ? date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  return <time dateTime={at} title={date.toLocaleString()}>{text}</time>
}

export const size = (bytes: number) =>
  bytes < 1e3 ? `${bytes} B` : bytes < 1e6 ? `${(bytes / 1e3).toFixed(0)} kB` : bytes < 1e9 ? `${(bytes / 1e6).toFixed(1)} MB` : `${(bytes / 1e9).toFixed(2)} GB`
