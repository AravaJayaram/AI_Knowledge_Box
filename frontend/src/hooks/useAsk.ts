import { useCallback, useEffect, useRef, useState } from 'react'
import {
  askQuestion,
  readableError,
  type QuerySource,
} from '../api/client'

// Question, answer and sources live in one hook because they change together.
// Custom hooks keep App free of fetch and abort logic without a state library.
export function useAsk() {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<string | null>(null)
  const [sources, setSources] = useState<QuerySource[]>([])
  const [cited, setCited] = useState<number[]>([])
  const [grounded, setGrounded] = useState<boolean | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
    }
  }, [])

  const ask = useCallback(async () => {
    const trimmed = question.trim()
    if (!trimmed) {
      setError('Enter a question before asking.')
      return
    }

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    setLoading(true)
    setError(null)
    setAnswer(null)
    setSources([])
    setCited([])
    setGrounded(null)

    try {
      const result = await askQuestion(trimmed, controller.signal)
      if (controller.signal.aborted) {
        return
      }
      setAnswer(result.answer)
      setSources(result.sources)
      setCited(result.cited)
      setGrounded(result.grounded)
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === 'AbortError') {
        return
      }
      if (controller.signal.aborted) {
        return
      }
      setError(readableError(caught))
      setAnswer(null)
      setSources([])
      setCited([])
      setGrounded(null)
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false)
      }
    }
  }, [question])

  return {
    question,
    setQuestion,
    answer,
    sources,
    cited,
    grounded,
    loading,
    error,
    ask,
  }
}
