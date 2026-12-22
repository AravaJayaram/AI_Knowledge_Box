import type { ItemSummary } from '../api/client'

type ItemListProps = {
  items: ItemSummary[]
  loading: boolean
  error: string | null
}

export function ItemList({ items, loading, error }: ItemListProps) {
  return (
    <section className="panel">
      <h2>Saved items</h2>
      {loading ? <p>Loading items…</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!loading && !error && items.length === 0 ? (
        <p>No items yet. Add a note or URL to get started.</p>
      ) : null}
      {items.length > 0 ? (
        <ul className="item-list">
          {items.map((item) => (
            <li key={item.id}>
              <div className="item-meta">
                <span className="badge">{item.source_type}</span>
                <span className={`status status-${item.status}`}>{item.status}</span>
                <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
              </div>
              <strong>{item.title}</strong>
              {item.url ? (
                <p>
                  <a href={item.url} target="_blank" rel="noreferrer">
                    {item.url}
                  </a>
                </p>
              ) : null}
              <p>{item.preview}</p>
              <p className="muted">{item.chunk_count} chunks</p>
              {item.error ? <p className="error">{item.error}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString()
}
