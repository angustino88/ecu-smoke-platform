import { autocompletion, completeFromList } from '@codemirror/autocomplete'
import { yaml } from '@codemirror/lang-yaml'
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import { linter, type Diagnostic } from '@codemirror/lint'
import { indentWithTab } from '@codemirror/commands'
import { keymap } from '@codemirror/view'
import { tags } from '@lezer/highlight'
import { basicSetup, EditorView } from 'codemirror'
import { useEffect, useRef, useState } from 'react'
import { parseDocument } from 'yaml'
import { fromYaml, toYaml } from './form'

const colors = HighlightStyle.define([
  { tag: [tags.propertyName, tags.definition(tags.propertyName)], color: 'var(--accent)' },
  { tag: tags.comment, color: 'var(--soft)' },
  { tag: tags.string, color: 'var(--good)' },
])

// The colors of the editor itself, for light and dark
const theme = EditorView.theme({
  '.cm-activeLine': { backgroundColor: 'color-mix(in srgb, var(--accent) 7%, transparent)' },
  '.cm-content': { caretColor: 'var(--text)' }, '.cm-cursor': { borderLeftColor: 'var(--text)' },
  '&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground': { background: 'var(--chosen)' },
  '.cm-tooltip': { background: 'var(--card)', border: '1px solid var(--line)', color: 'var(--text)' },
  '.cm-tooltip-autocomplete > ul > li[aria-selected]': { background: 'var(--accent-fill)', color: 'var(--accent-ink)' },
  '.cm-panels': { background: 'var(--sunk)', color: 'var(--text)' }, '.cm-foldPlaceholder': { background: 'var(--sunk)', border: '0', color: 'var(--soft)' },
})

const mistakes = linter((view): Diagnostic[] => parseDocument(view.state.doc.toString()).errors.map((error) => ({
  from: Math.min(error.pos[0], view.state.doc.length), to: Math.min(Math.max(error.pos[1], error.pos[0]), view.state.doc.length), severity: 'error', message: error.message.split('\n')[0]!,
})), { delay: 300 })

/** The same content as text. A text with a mistake stays here until it is correct. */
export default function YamlBox<T>({ value, onChange, label, words = [], readOnly }: { value: T; onChange?: (value: T) => void; label: string; words?: string[]; readOnly?: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const [problem, setProblem] = useState('')
  const latest = useRef(onChange)
  useEffect(() => { latest.current = onChange })
  useEffect(() => {
    const view = new EditorView({
      parent: box.current!,
      doc: toYaml(value),
      extensions: [
        basicSetup, yaml(), syntaxHighlighting(colors), theme, mistakes, EditorView.lineWrapping, keymap.of([indentWithTab]),
        autocompletion({ override: words.length ? [completeFromList(words.map((word) => ({ label: word })))] : undefined }),
        EditorView.contentAttributes.of({ 'aria-label': label }), EditorView.editable.of(!readOnly),
        EditorView.updateListener.of((update) => {
          if (!update.docChanged) return
          try {
            latest.current?.(fromYaml(update.state.doc.toString()) as T)
            setProblem('')
          } catch (error) { setProblem((error as Error).message.split('\n')[0]!) }
        }),
      ],
    })
    view.scrollDOM.tabIndex = 0 // long lines and texts can be scrolled without a mouse
    return () => view.destroy()
  }, []) // the editor keeps the text itself, so it is made only once
  return <div className="yaml">
    <div ref={box} />
    {problem && <p className="note bad" role="alert">{problem} The last correct text is used until this is solved.</p>}
  </div>
}
