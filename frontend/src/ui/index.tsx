import { ChevronDown, ChevronLeft, ChevronRight, ChevronsUpDown, ChevronUp, CircleCheck, Search, X } from 'lucide-react'
import { AlertDialog, Dialog as Radix, DropdownMenu, Tabs as RadixTabs, Tooltip } from 'radix-ui'
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode, type RefObject } from 'react'
import { go } from '../router'

export * from './state'
export * from './time'

// ---- Page

export interface Crumb { title: string; to?: string }

export function Page({ title, crumbs, about, badge, actions, children }: {
  title: ReactNode; crumbs?: Crumb[]; about?: ReactNode; badge?: ReactNode; actions?: ReactNode; children: ReactNode
}) {
  return <div className="page">
    <header className="page-head">
      <div>
        {crumbs && <nav className="crumbs" aria-label="Where you are">{crumbs.map((c) => (
          <span key={c.title}>{c.to ? <a href={c.to}>{c.title}</a> : c.title}</span>
        ))}</nav>}
        <h1>{title}{badge}</h1>
        {about && <div className="about">{about}</div>}
      </div>
      <div className="actions">{actions}</div>
    </header>
    {children}
  </div>
}

export function Panel({ id, title, about, actions, flush, children, className = '' }: {
  id?: string; title?: ReactNode; about?: ReactNode; actions?: ReactNode; flush?: boolean; children: ReactNode; className?: string
}) {
  return <section id={id} className={`panel ${className}`}>
    {(title || actions) && <header><div>{title && <h2>{title}</h2>}{about && <p>{about}</p>}</div>{actions && <div className="actions">{actions}</div>}</header>}
    <div className={flush ? '' : 'inside'}>{children}</div>
  </section>
}

export const Failure = ({ error }: { error: unknown }) =>
  error ? <p className="note bad" role="alert">{(error as Error).message}</p> : null

export const Note = ({ tone = 'none', children }: { tone?: 'none' | 'bad' | 'warn' | 'good'; children: ReactNode }) => <div className={`note ${tone}`}>{children}</div>

/** Says what belongs here and how to get it */
export const Empty = ({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="empty">{icon}<h2>{title}</h2>{children && <p>{children}</p>}{action}</div>
)

/** The shape of what comes, while it is loading. Not at once, because most answers are fast. */
export function Loading({ rows = 6 }: { rows?: number }) {
  return <div className="skeleton" role="status" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <i key={i} />)}</div>
}

export const Fact = ({ name, children }: { name: string; children: ReactNode }) => <div><dt>{name}</dt><dd>{children}</dd></div>

// ---- Controls

export const Tip = ({ text, children, side, card }: { text: ReactNode; children: ReactNode; side?: 'right'; card?: boolean }) => (
  <Tooltip.Root>
    <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
    <Tooltip.Portal><Tooltip.Content className={`tip ${card ? 'card' : ''}`} side={side} sideOffset={side ? 10 : 5} collisionPadding={8}>{text}</Tooltip.Content></Tooltip.Portal>
  </Tooltip.Root>
)
export const TipProvider = ({ children }: { children: ReactNode }) => <Tooltip.Provider delayDuration={350}>{children}</Tooltip.Provider>

/** A button with only an icon always has a name and a tooltip */
export const IconButton = ({ name, children, ...rest }: { name: string; children: ReactNode } & React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <Tip text={name}><button type="button" className="icon-button" aria-label={name} {...rest}>{children}</button></Tip>
)

export interface Item { name: ReactNode; icon?: ReactNode; about?: ReactNode; href?: string; download?: boolean; onSelect?: () => void; danger?: boolean; disabled?: boolean; checked?: boolean }

export function Menu({ trigger, items, align = 'end' }: { trigger: ReactNode; items: (Item | null | false)[]; align?: 'start' | 'end' }) {
  return <DropdownMenu.Root>
    <DropdownMenu.Trigger asChild>{trigger}</DropdownMenu.Trigger>
    <DropdownMenu.Portal>
      <DropdownMenu.Content className="menu" align={align} sideOffset={4} collisionPadding={8}>
        {items.map((item, index) => item === null ? <DropdownMenu.Separator key={index} /> : item && (
          <DropdownMenu.Item key={index} asChild={Boolean(item.href)} disabled={item.disabled} className={item.danger ? 'danger' : ''} onSelect={item.onSelect}>
            {item.href
              ? <a href={item.href} {...(item.download ? { target: '_blank', rel: 'noreferrer' } : {})}>{item.icon}<span>{item.name}{item.about && <small>{item.about}</small>}</span></a>
              : <>{item.icon}<span>{item.name}{item.about && <small>{item.about}</small>}</span>{item.checked && <CircleCheck className="chosen" aria-label="Chosen" />}</>}
          </DropdownMenu.Item>
        ))}
      </DropdownMenu.Content>
    </DropdownMenu.Portal>
  </DropdownMenu.Root>
}

export function Tabs({ value, onChange, items, children }: { value: string; onChange: (value: string) => void; items: { key: string; title: ReactNode; count?: number }[]; children: ReactNode }) {
  return <RadixTabs.Root value={value} onValueChange={onChange}>
    <RadixTabs.List className="tabs">{items.map((item) => (
      <RadixTabs.Trigger key={item.key} value={item.key}>{item.title}{item.count !== undefined && <span className="count">{item.count}</span>}</RadixTabs.Trigger>
    ))}</RadixTabs.List>
    <RadixTabs.Content value={value} tabIndex={-1}>{children}</RadixTabs.Content>
  </RadixTabs.Root>
}

/** One of a few */
export function Choice<T extends string>({ label, value, onChange, options }: { label: string; value: T; onChange: (value: T) => void; options: { key: T; title: ReactNode; count?: number }[] }) {
  return <div className="choice" role="group" aria-label={label}>{options.map((o) => (
    <button key={o.key} type="button" aria-pressed={o.key === value} onClick={() => onChange(o.key)}>{o.title}{o.count !== undefined && <span className="count">{o.count}</span>}</button>
  ))}</div>
}

/** Waits until the person stops typing before it tells anybody */
export function SearchBox({ value, onChange, placeholder = 'Search', wait = 200, box }: { value: string; onChange: (value: string) => void; placeholder?: string; wait?: number; box?: RefObject<HTMLInputElement | null> }) {
  const [text, setText] = useState(value)
  const known = useRef(value)
  if (known.current !== value) { known.current = value; if (text !== value) setText(value) }
  useEffect(() => {
    if (text === known.current) return
    const timer = setTimeout(() => { known.current = text; onChange(text) }, wait)
    return () => clearTimeout(timer)
  })
  return <label className="search"><Search aria-hidden /><input ref={box} type="search" placeholder={placeholder} aria-label={placeholder} value={text} onChange={(event) => { setText(event.target.value); if (!wait) { known.current = event.target.value; onChange(event.target.value) } }} /></label>
}

export const Field = ({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) => (
  <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
)

// ---- Table

export interface Column<T> {
  key: string
  title: string
  cell: (row: T) => ReactNode
  sort?: (row: T) => string | number | null | undefined
  kind?: 'number' | 'wide' | 'tight'
}

/** Sorts, shows one page at a time, and a click anywhere in a row opens it */
export function Table<T>({ rows, columns, rowKey, href, start, page: perPage = 50, label, chosen, onChoose }: {
  rows: T[]; columns: Column<T>[]; rowKey: (row: T) => string | number; href?: (row: T) => string; start?: [string, 1 | -1]
  page?: number; label: string; chosen?: string | number | null; onChoose?: (row: T) => void
}) {
  const [order, setOrder] = useState<[string, 1 | -1] | undefined>(start)
  const [page, setPage] = useState(1)
  const by = order && columns.find((c) => c.key === order[0])?.sort
  const sorted = by
    ? rows.toSorted((a, b) => {
        const [x, y] = [by(a), by(b)]
        if (x === y) return 0
        if (x === null || x === undefined) return 1 // without a value always at the end
        if (y === null || y === undefined) return -1
        return (typeof x === 'string' ? x.localeCompare(String(y), undefined, { numeric: true }) : x < Number(y) ? -1 : 1) * order[1]
      })
    : rows
  const pages = Math.max(1, Math.ceil(rows.length / perPage))
  const at = Math.min(page, pages)
  const open = href || onChoose
  return <>
    <div className="scroll"><table aria-label={label}>
      <thead><tr>{columns.map((c) => {
        const way = order?.[0] === c.key ? order[1] : 0
        const Arrow = way === 1 ? ChevronUp : way === -1 ? ChevronDown : ChevronsUpDown
        return <th key={c.key} className={c.kind} aria-sort={way ? (way === 1 ? 'ascending' : 'descending') : undefined}>
          {c.sort ? <button type="button" className={way ? 'on' : ''} onClick={() => setOrder([c.key, way === 1 ? -1 : 1])}>{c.title}<Arrow aria-hidden /></button> : c.title}
        </th>
      })}</tr></thead>
      <tbody>{sorted.slice((at - 1) * perPage, at * perPage).map((row) => {
        const key = rowKey(row)
        return <tr key={key} className={open ? 'opens' : ''} aria-selected={chosen === undefined ? undefined : chosen === key}
          onClick={open && ((event) => {
            if ((event.target as Element).closest('a, button, input, select, label') || getSelection()?.toString()) return
            if (onChoose) onChoose(row)
            else if (event.ctrlKey || event.metaKey) window.open(href!(row), '_blank')
            else void go(href!(row))
          })}>
          {columns.map((c) => <td key={c.key} className={c.kind}>{c.cell(row)}</td>)}
        </tr>
      })}</tbody>
    </table></div>
    {rows.length > perPage && <Pager page={at} size={perPage} total={rows.length} onChange={setPage} />}
  </>
}

export function Pager({ page, size, total, onChange }: { page: number; size: number; total: number; onChange: (page: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size))
  return <nav className="pager" aria-label="Pages">
    <span>{total ? `${(page - 1) * size + 1} to ${Math.min(page * size, total)} of ${total}` : 'Nothing found'}</span>
    <IconButton name="Page before" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft /></IconButton>
    <span>Page {page} of {last}</span>
    <IconButton name="Next page" disabled={page >= last} onClick={() => onChange(page + 1)}><ChevronRight /></IconButton>
  </nav>
}

// ---- Dialogs and messages

export function Dialog({ title, about, onClose, children, wide }: { title: string; about?: ReactNode; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return <Radix.Root open onOpenChange={(open) => { if (!open) onClose() }}>
    <Radix.Portal>
      <Radix.Overlay className="overlay" />
      <Radix.Content className={`dialog ${wide ? 'wide' : ''}`} {...(about ? {} : { 'aria-describedby': undefined })} onInteractOutside={(event) => event.preventDefault()}>
        <header><Radix.Title>{title}</Radix.Title><Radix.Close className="icon-button" aria-label="Close"><X /></Radix.Close></header>
        {about && <Radix.Description>{about}</Radix.Description>}
        {children}
      </Radix.Content>
    </Radix.Portal>
  </Radix.Root>
}

function store<T>(start: T) {
  let value = start
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set: (next: T) => { value = next; listeners.forEach((tell) => tell()) },
    use: () => useSyncExternalStore((tell) => { listeners.add(tell); return () => { listeners.delete(tell) } }, () => value),
  }
}

interface Question { title: string; text: string; yes: string; danger: boolean; done: (yes: boolean) => void }
const question = store<Question | null>(null)

/** A dialog in place of the one of the browser: `if (await sure('Delete the build?', …))` */
export const sure = (title: string, text: string, yes: string, danger = true) =>
  new Promise<boolean>((done) => question.set({ title, text, yes, danger, done }))

const messages = store<{ id: number; text: string }[]>([])
let count = 0

/** Something has worked, and the page itself does not show it clearly */
export function toast(text: string) {
  const id = ++count
  messages.set([...messages.get(), { id, text }])
  setTimeout(() => messages.set(messages.get().filter((m) => m.id !== id)), 5000)
}

/** Once in the page, for `sure` and `toast` */
export function Messages() {
  const open = question.use()
  const list = messages.use()
  const end = (yes: boolean) => { question.set(null); open?.done(yes) }
  return <>
    <AlertDialog.Root open={open !== null} onOpenChange={(next) => { if (!next) end(false) }}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        {open && <AlertDialog.Content className="dialog small">
          <header><AlertDialog.Title>{open.title}</AlertDialog.Title></header>
          <AlertDialog.Description>{open.text}</AlertDialog.Description>
          <footer><AlertDialog.Cancel className="button">Cancel</AlertDialog.Cancel><button className={open.danger ? 'button danger' : 'button main'} onClick={() => end(true)}>{open.yes}</button></footer>
        </AlertDialog.Content>}
      </AlertDialog.Portal>
    </AlertDialog.Root>
    <div className="toasts" role="status">{list.map((m) => <p key={m.id}><CircleCheck aria-hidden />{m.text}</p>)}</div>
  </>
}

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

/** One key does something, but not while a person types or a dialog is open */
export function useKeys(keys: Record<string, () => void>) {
  const latest = useRef(keys)
  useEffect(() => { latest.current = keys })
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.ctrlKey || event.metaKey || event.altKey || target.isContentEditable || /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName)) return
      if (document.querySelector('[role=dialog], [role=alertdialog], [role=menu]')) return
      const work = latest.current[event.key]
      if (!work) return
      event.preventDefault()
      work()
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
}

/** Also with Ctrl S. Some fields give their text when they lose the focus, so this comes first. */
export function SaveButton({ disabled, save }: { disabled: boolean; save: () => void }) {
  const button = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's') return
      event.preventDefault()
      if (document.querySelector('[role=dialog], [role=alertdialog]')) return
      const field = document.activeElement as HTMLElement | null
      field?.blur()
      setTimeout(() => { button.current?.click(); field?.focus() })
    }
    addEventListener('keydown', press)
    return () => removeEventListener('keydown', press)
  }, [])
  return <button ref={button} className="button main" title="Ctrl S" disabled={disabled} onClick={save}>Save</button>
}
