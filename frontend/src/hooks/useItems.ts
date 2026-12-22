import { useCallback, useEffect, useState } from 'react'
import {
  ingestItem,
  listItems,
  readableError,
  type IngestRequest,
  type ItemSummary,
} from '../api/client'

const POLL_INTERVAL_MS = 2000

// Local state is enough: this is a single-user screen with one item list.
// A store library would add indirection without sharing state across routes.
export function useItems() {
  const [items, setItems] = useState<ItemSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [addError, setAddError] = useState<string | null>(null)

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await listItems(signal)
      setItems(data.items)
      setError(null)
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') {
        return
      }
      setError(readableError(caught))
    } finally {
      if (!signal?.aborted) {
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void refresh(controller.signal)
    return () => controller.abort()
  }, [refresh])

  const hasPending = items.some((item) => item.status === 'pending')

  useEffect(() => {
    if (!hasPending) {
      return
    }
    // Poll only while ingest is in flight. A permanent interval would keep
    // hitting GET /items after every item is ready or failed.
    const timerId = window.setInterval(() => {
      void refresh()
    }, POLL_INTERVAL_MS)
    return () => window.clearInterval(timerId)
  }, [hasPending, refresh])

  const addItem = useCallback(
    async (payload: IngestRequest) => {
      setAdding(true)
      setAddError(null)
      try {
        await ingestItem(payload)
        await refresh()
      } catch (caught) {
        setAddError(readableError(caught))
        throw caught
      } finally {
        setAdding(false)
      }
    },
    [refresh],
  )

  return {
    items,
    loading,
    error,
    adding,
    addError,
    addItem,
    refresh,
  }
}
