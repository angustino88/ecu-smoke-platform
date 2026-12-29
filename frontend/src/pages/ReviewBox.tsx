import { MessageSquarePlus } from 'lucide-react'
import { useState } from 'react'
import { call, type Cause, type Review, type Run, type RunTest } from '../api'
import { useReload } from '../data'
import { runPath } from '../router'
import { Dialog, Failure, Field, Tag, Time, toast, useAction, useKeys } from '../ui'
import { CAUSE } from './logic'

const link = (ticket: string) => (/^https?:\/\//.test(ticket) ? <a href={ticket} target="_blank" rel="noreferrer">{ticket.replace(/^https?:\/\/(www\.)?/, '')}</a> : ticket)

/** Why has it failed? A person says it. The verdict of the test does not change by that. */
export function ReviewBox({ run, test, open, canEdit }: { run: Run; test: RunTest; open: RunTest[]; canEdit: boolean }) {
  const [writing, setWriting] = useState<Partial<Review> | null>(null)
  const { busy, error, act } = useAction()
  const reload = useReload()
  useKeys({ r: () => { if (canEdit) setWriting({}) } })
  const save = (ids: number[], review: { cause: Cause; comment: string; ticket: string }) => act(async () => {
    await call('POST', `/runs/${run.id}/reviews`, { tests: ids, ...review })
    await reload('results', 'overview', 'runs', 'past')
    setWriting(null)
    toast(ids.length > 1 ? `Review saved for ${ids.length} tests` : 'Review saved')
  })
  const [last, ...older] = test.reviews.toReversed()
  const known = test.known
  return <>
    {last ? <div className="note reviews">
      <div className="row"><Tag tone={last.cause === 'none' ? 'good' : 'busy'}>{CAUSE[last.cause].name}</Tag><span className="soft">{last.who}, <Time at={last.at} /></span>{last.ticket && <span>{link(last.ticket)}</span>}
        {canEdit && <button className="button small" style={{ marginLeft: 'auto' }} onClick={() => setWriting(last)}>Change</button>}</div>
      {last.comment && <p>{last.comment}</p>}
      {older.length > 0 && <details><summary>Earlier reviews ({older.length})</summary>{older.map((r) => <p key={r.at} className="soft">{CAUSE[r.cause].name}, {r.who}, <Time at={r.at} />{r.comment && `: ${r.comment}`}</p>)}</details>}
    </div> : <div className="note row">
      {known ? <span style={{ flex: '1 1 260px' }}><b>Known problem?</b> The same failure in <a href={runPath(known.run)}>run {known.run}</a> was reviewed as “{CAUSE[known.cause].name}” by {known.who}{known.comment && `: ${known.comment}`}{known.ticket && <>, {link(known.ticket)}</>}</span>
        : <span style={{ flex: '1 1 260px' }}>Nobody has said yet why this test has failed.</span>}
      {canEdit && known && <button className="button small main" disabled={busy} onClick={() => void save([test.id], { cause: known.cause, comment: known.comment, ticket: known.ticket })}>Same cause</button>}
      {canEdit && <button className="button small" onClick={() => setWriting({})}><MessageSquarePlus />Review</button>}
    </div>}
    {!writing && <Failure error={error} />}
    {writing && <ReviewDialog start={writing} test={test} open={open} busy={busy} error={error} onSave={save} onClose={() => setWriting(null)} />}
  </>
}

function ReviewDialog({ start, test, open, busy, error, onSave, onClose }: {
  start: Partial<Review>; test: RunTest; open: RunTest[]; busy: boolean; error: unknown
  onSave: (ids: number[], review: { cause: Cause; comment: string; ticket: string }) => void; onClose: () => void
}) {
  const [cause, setCause] = useState<Cause | null>(start.cause ?? null)
  const [comment, setComment] = useState(start.comment ?? '')
  const [ticket, setTicket] = useState(start.ticket ?? '')
  const [also, setAlso] = useState<number[]>([])
  return <Dialog title={`Why has ${test.key} failed?`} onClose={onClose} about="The result of the test stays as it is. Your answer is kept with your name and the time.">
    <form onSubmit={(event) => { event.preventDefault(); if (cause) onSave([test.id, ...also], { cause, comment, ticket }) }}>
      <fieldset className="stack" style={{ gap: 8 }}><legend className="field"><span>Cause</span></legend>
        {(Object.keys(CAUSE) as Cause[]).map((key) => <label key={key} className="check"><input type="radio" name="cause" required style={{ width: 16, minHeight: 0 }} checked={cause === key} onChange={() => setCause(key)} /><span>{CAUSE[key].name} <small>{CAUSE[key].about}</small></span></label>)}
      </fieldset>
      <Field label="What did you find?"><textarea rows={3} maxLength={2000} value={comment} onChange={(event) => setComment(event.target.value)} /></Field>
      <Field label="Ticket" hint="Number or link"><input maxLength={300} value={ticket} onChange={(event) => setTicket(event.target.value)} /></Field>
      {open.length > 0 && <fieldset className="stack" style={{ gap: 6, maxHeight: 180, overflowY: 'auto' }}><legend className="field"><span>The same cause also for</span></legend>
        {open.map((t) => <label key={t.id} className="check"><input type="checkbox" checked={also.includes(t.id)} onChange={(event) => setAlso(event.target.checked ? [...also, t.id] : also.filter((id) => id !== t.id))} /><code>{t.key}</code><small className="clip">{t.reason}</small></label>)}
      </fieldset>}
      <Failure error={error} />
      <footer><button type="button" className="button" onClick={onClose}>Cancel</button><button className="button main" disabled={busy || !cause}>{also.length ? `Save for ${also.length + 1} tests` : 'Save'}</button></footer>
    </form>
  </Dialog>
}
