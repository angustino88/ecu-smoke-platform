import { useState } from 'react'
import { fromYaml, toYaml } from './form'

/** The same content as text. A text with a mistake stays here until it is correct. */
export function YamlBox<T>({ value, onChange, rows = 24, label }: { value: T; onChange: (value: T) => void; rows?: number; label: string }) {
  const [text, setText] = useState(() => toYaml(value))
  const [problem, setProblem] = useState('')
  return <div className="yaml">
    <textarea
      aria-label={label} spellCheck={false} rows={rows} value={text}
      onChange={(event) => {
        setText(event.target.value)
        try {
          onChange(fromYaml(event.target.value) as T)
          setProblem('')
        } catch (error) { setProblem((error as Error).message.split('\n')[0]!) }
      }}
      onKeyDown={(event) => {
        // Only spaces are allowed in YAML. Shift+Tab still leaves the box.
        if (event.key !== 'Tab' || event.shiftKey) return
        event.preventDefault()
        document.execCommand('insertText', false, '  ')
      }}
    />
    {problem && <p className="failure" role="alert">{problem} The last correct text is used until this is solved.</p>}
  </div>
}
