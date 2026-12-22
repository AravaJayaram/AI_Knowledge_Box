import { useEffect, useRef } from 'react'
import type { QuerySource } from '../api/client'

type SourceListProps = {
  sources: QuerySource[]
  cited: number[]
  highlighted: number | null
}

export function SourceList({ sources, cited, highlighted }: SourceListProps) {
  const citedNumbers = new Set(cited)
  const highlightedRef = useRef<HTMLLIElement | null>(null)

  useEffect(() => {
    highlightedRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [highlighted])

  return (
    <section className="panel">
      <h2>Sources</h2>
      {sources.length === 0 ? (
        <p>No sources for this answer.</p>
      ) : (
        <ol className="source-list">
          {sources.map((source) => {
            const isHighlighted = highlighted === source.n
            return (
              <li
                key={`${source.item_id}-${source.n}`}
                id={`source-${source.n}`}
                ref={isHighlighted ? highlightedRef : null}
                className={isHighlighted ? 'highlighted' : ''}
              >
                <div className="item-meta">
                  <span className="badge">[{source.n}]</span>
                  <span className="badge">{source.source_type}</span>
                  <span className="badge">
                    {citedNumbers.has(source.n) ? 'cited' : 'retrieved only'}
                  </span>
                  <span>score {source.score.toFixed(4)}</span>
                </div>
                <strong>{source.title}</strong>
                {source.url ? (
                  <p>
                    <a href={source.url} target="_blank" rel="noreferrer">
                      {source.url}
                    </a>
                  </p>
                ) : null}
                <p>{source.snippet}</p>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}
