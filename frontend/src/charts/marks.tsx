import { useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode } from 'react'
import type { State } from '../api'
import { LABEL, StateIcon, TONE } from '../ui'

/**
 * Many small marks, such as one square for each test, are one control: the pointer or the arrow keys choose a mark,
 * and Enter or a click opens it. So a person with a keyboard has one stop, and not a hundred.
 */
export function useMarks(count: number, onOpen?: (index: number) => void) {
  const root = useRef<HTMLDivElement>(null)
  const [at, setAt] = useState<{ index: number; box: DOMRect } | null>(null)
  const choose = (index: number) => {
    const mark = root.current?.querySelector(`[data-mark="${index}"]`)
    setAt(mark ? { index, box: mark.getBoundingClientRect() } : null)
  }
  const under = (event: PointerEvent | MouseEvent) => (event.target as Element).closest<HTMLElement>('[data-mark]')?.dataset.mark
  const chosen = at && at.index < count ? at : null
  return {
    chosen,
    control: {
      ref: root,
      role: 'group',
      tabIndex: count ? 0 : undefined,
      onPointerOver: (event: PointerEvent) => { const mark = under(event); if (mark === undefined) setAt(null); else choose(Number(mark)) },
      onPointerLeave: () => setAt(null),
      onBlur: () => setAt(null),
      onClick: (event: MouseEvent) => { const mark = under(event); if (mark !== undefined && onOpen) { event.stopPropagation(); onOpen(Number(mark)) } },
      onKeyDown: (event: KeyboardEvent) => {
        const by = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
        if (by) choose(Math.max(0, Math.min(count - 1, (chosen?.index ?? (by > 0 ? -1 : count)) + by)))
        else if (event.key === 'Enter' && chosen) onOpen?.(chosen.index)
        else if (event.key === 'Escape' && chosen) setAt(null)
        else return
        event.preventDefault()
      },
    },
  }
}

/** Beside its mark, and above everything, so that no table cuts it off */
export function FloatTip({ box, children }: { box: DOMRect; children: ReactNode }) {
  const below = box.bottom < innerHeight - 170
  const left = Math.max(150, Math.min(innerWidth - 150, box.left + box.width / 2))
  return <div className="chart-tip float" role="status" style={{ left, ...(below ? { top: box.bottom + 8 } : { bottom: innerHeight - box.top + 8 }) }}>{children}</div>
}

export interface Cell { key: string; state: State; title: string; about?: ReactNode }

/** One small mark for each result. `strip` is a row of runs, `map` is a field with one square for each test. */
export function Cells({ cells, label, kind = 'strip', chosen, onOpen }: { cells: Cell[]; label: string; kind?: 'strip' | 'map'; chosen?: string | null; onOpen?: (key: string) => void }) {
  const { chosen: at, control } = useMarks(cells.length, onOpen && ((index) => onOpen(cells[index]!.key)))
  const cell = at && cells[at.index]
  return <div className={`cells-${kind} ${onOpen ? 'opens' : ''}`} aria-label={`${label}. Arrow keys choose one${onOpen ? ', Enter opens it' : ''}.`} {...control}>
    {cells.map((c, index) => <i key={c.key} data-mark={index} className={`${TONE[c.state]} ${c.state === 'running' ? 'now' : ''} ${c.key === chosen ? 'chosen' : ''} ${at?.index === index ? 'on' : ''}`} />)}
    {at && cell && <FloatTip box={at.box}><b>{cell.title}</b>{cell.about && <small>{cell.about}</small>}<div><StateIcon state={cell.state} quiet />{LABEL[cell.state]}</div></FloatTip>}
  </div>
}
