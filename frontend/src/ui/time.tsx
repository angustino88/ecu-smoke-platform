import { useEffect, useState } from 'react'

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
  if (s < 3600) return `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ''}`
  return `${Math.floor(s / 3600)} h${s % 3600 >= 60 ? ` ${Math.floor((s % 3600) / 60)} min` : ''}`
}

/** `5 min ago` for the last hours, then day and time. The tooltip always has all of it. */
export function ago(at: string, now = Date.now()): string {
  const date = new Date(at)
  const seconds = (now - date.getTime()) / 1000
  if (seconds >= 0 && seconds < 45) return 'just now'
  if (seconds >= 0 && seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min ago`
  const clock = date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  const day = new Date(now)
  if (date.toDateString() === day.toDateString()) return `Today ${clock}`
  day.setDate(day.getDate() - 1)
  if (date.toDateString() === day.toDateString()) return `Yesterday ${clock}`
  const year = date.getFullYear() === new Date(now).getFullYear() ? undefined : 'numeric'
  return `${date.toLocaleDateString([], { day: 'numeric', month: 'short', year })} ${clock}`
}

export const Time = ({ at }: { at: string | null }) =>
  at && <time dateTime={at} title={new Date(at).toLocaleString()}>{ago(at)}</time>

export const size = (bytes: number) =>
  bytes < 1e3 ? `${bytes} B` : bytes < 1e6 ? `${(bytes / 1e3).toFixed(0)} kB` : bytes < 1e9 ? `${(bytes / 1e6).toFixed(1)} MB` : `${(bytes / 1e9).toFixed(2)} GB`

/** A measured value: enough digits to compare, no noise */
export const number = (value: number) => {
  const rounded = Number(value.toPrecision(Math.abs(value) >= 1000 ? 6 : 4))
  return rounded.toLocaleString('en-US', { maximumFractionDigits: 6 })
}

export const percent = (share: number) => `${(share * 100).toLocaleString('en-US', { maximumFractionDigits: share > 0.99 && share < 1 ? 2 : 1 })} %`
