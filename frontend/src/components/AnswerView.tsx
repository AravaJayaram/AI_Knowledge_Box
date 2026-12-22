type AnswerViewProps = {
  answer: string | null
  grounded: boolean | null
  loading: boolean
  error: string | null
  onCitationClick: (n: number) => void
}

export function AnswerView({
  answer,
  grounded,
  loading,
  error,
  onCitationClick,
}: AnswerViewProps) {
  return (
    <section className="panel">
      <h2>Answer</h2>
      {loading ? <p>Looking through your saved content…</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!loading && !error && answer === null ? (
        <p>Ask a question to see an answer from your saved items.</p>
      ) : null}
      {!loading && grounded === false ? (
        <p className="muted">No relevant saved content found</p>
      ) : null}
      {!loading && grounded !== false && answer !== null ? (
        <p className="answer">{renderAnswer(answer, onCitationClick)}</p>
      ) : null}
    </section>
  )
}

function renderAnswer(answer: string, onCitationClick: (n: number) => void) {
  // Split into text and [n] tokens, then render React nodes. This keeps the
  // model output as text and never injects HTML from the answer.
  const parts = answer.split(/(\[\d+\])/g)
  return parts.map((part, index) => {
    const match = part.match(/^\[(\d+)\]$/)
    if (!match) {
      return <span key={index}>{part}</span>
    }
    const n = Number(match[1])
    return (
      <button
        key={index}
        type="button"
        className="citation"
        onClick={() => onCitationClick(n)}
      >
        [{n}]
      </button>
    )
  })
}
