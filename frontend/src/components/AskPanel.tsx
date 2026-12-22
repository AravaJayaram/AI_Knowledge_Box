import type { FormEvent } from 'react'

type AskPanelProps = {
  question: string
  loading: boolean
  onQuestionChange: (value: string) => void
  onAsk: () => Promise<void>
}

export function AskPanel({
  question,
  loading,
  onQuestionChange,
  onAsk,
}: AskPanelProps) {
  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (loading) {
      return
    }
    void onAsk()
  }

  return (
    <section className="panel">
      <h2>Ask</h2>
      <form onSubmit={handleSubmit}>
        <label>
          Question
          <textarea
            value={question}
            onChange={(event) => onQuestionChange(event.target.value)}
            rows={3}
            disabled={loading}
            required
          />
        </label>
        <button type="submit" disabled={loading || !question.trim()}>
          {loading ? 'Asking…' : 'Ask'}
        </button>
      </form>
    </section>
  )
}
