import { useState, type FormEvent } from 'react'
import type { IngestRequest, SourceType } from '../api/client'

type AddItemFormProps = {
  adding: boolean
  error: string | null
  onAdd: (payload: IngestRequest) => Promise<void>
}

export function AddItemForm({ adding, error, onAdd }: AddItemFormProps) {
  const [mode, setMode] = useState<SourceType>('note')
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [url, setUrl] = useState('')

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (adding) {
      return
    }
    try {
      if (mode === 'note') {
        const trimmed = content.trim()
        if (!trimmed) {
          return
        }
        const payload: IngestRequest = title.trim()
          ? { type: 'note', content: trimmed, title: title.trim() }
          : { type: 'note', content: trimmed }
        await onAdd(payload)
        setTitle('')
        setContent('')
        return
      }
      const trimmedUrl = url.trim()
      if (!trimmedUrl) {
        return
      }
      await onAdd({ type: 'url', url: trimmedUrl })
      setUrl('')
    } catch {
      // The hook already stores a readable error. Keep the form values so the
      // user can fix and retry without retyping.
    }
  }

  return (
    <section className="panel">
      <h2>Add item</h2>
      <div className="toggle" role="group" aria-label="Item type">
        <button
          type="button"
          className={mode === 'note' ? 'active' : ''}
          onClick={() => setMode('note')}
          disabled={adding}
        >
          Note
        </button>
        <button
          type="button"
          className={mode === 'url' ? 'active' : ''}
          onClick={() => setMode('url')}
          disabled={adding}
        >
          URL
        </button>
      </div>
      <form onSubmit={(event) => void handleSubmit(event)}>
        {mode === 'note' ? (
          <>
            <label>
              Title (optional)
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                disabled={adding}
              />
            </label>
            <label>
              Note
              <textarea
                value={content}
                onChange={(event) => setContent(event.target.value)}
                rows={6}
                disabled={adding}
                required
              />
            </label>
          </>
        ) : (
          <label>
            URL
            <input
              type="url"
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="https://example.com"
              disabled={adding}
              required
            />
          </label>
        )}
        <button type="submit" disabled={adding}>
          {adding ? 'Saving…' : 'Save'}
        </button>
      </form>
      {error ? <p className="error">{error}</p> : null}
    </section>
  )
}
