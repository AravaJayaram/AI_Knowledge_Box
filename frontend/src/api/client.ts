export type SourceType = 'note' | 'url'
export type ItemStatus = 'pending' | 'ready' | 'failed'

export type ItemSummary = {
  id: string
  source_type: SourceType
  title: string
  url: string | null
  preview: string
  status: ItemStatus
  error: string | null
  chunk_count: number
  created_at: string
}

export type ItemListResponse = {
  items: ItemSummary[]
}

export type NoteIngestRequest = {
  type: 'note'
  content: string
  title?: string
}

export type UrlIngestRequest = {
  type: 'url'
  url: string
}

export type IngestRequest = NoteIngestRequest | UrlIngestRequest

export type IngestAcceptedResponse = {
  id: string
  status: 'pending'
}

export type QuerySource = {
  n: number
  item_id: string
  title: string
  url: string | null
  source_type: SourceType
  snippet: string
  score: number
}

export type QueryResponse = {
  answer: string
  sources: QuerySource[]
  cited: number[]
  grounded: boolean
}

type ApiErrorBody = {
  error?: {
    code?: string
    message?: string
    request_id?: string
  }
}

export class ApiError extends Error {
  readonly requestId: string | null

  constructor(message: string, requestId: string | null) {
    super(message)
    this.name = 'ApiError'
    this.requestId = requestId
  }
}

export function readableError(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message
  }
  if (error instanceof DOMException && error.name === 'AbortError') {
    return 'The request was cancelled.'
  }
  if (error instanceof Error) {
    return error.message
  }
  return 'Something went wrong. Retry the request.'
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError(
      'Could not reach the API. Start the backend on port 8000 and retry.',
      null,
    )
  }

  const payload = await readJson(response)
  if (!response.ok) {
    throw new ApiError(formatApiError(payload, response.status), readRequestId(payload, response))
  }
  return payload as T
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) {
    return null
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    throw new ApiError(
      `The API returned a non-JSON response (HTTP ${response.status}). Retry, and check the backend logs.`,
      response.headers.get('X-Request-ID'),
    )
  }
}

function formatApiError(payload: unknown, status: number): string {
  const body = payload as ApiErrorBody | null
  const message = body?.error?.message
  const requestId = body?.error?.request_id
  if (message && requestId) {
    return `${message} (request_id: ${requestId})`
  }
  if (message) {
    return message
  }
  return `The API request failed with HTTP ${status}. Retry, and check the backend logs.`
}

function readRequestId(payload: unknown, response: Response): string | null {
  const body = payload as ApiErrorBody | null
  return body?.error?.request_id ?? response.headers.get('X-Request-ID')
}

export function listItems(signal?: AbortSignal): Promise<ItemListResponse> {
  return requestJson<ItemListResponse>('/items', { signal })
}

export function ingestItem(
  body: IngestRequest,
  signal?: AbortSignal,
): Promise<IngestAcceptedResponse> {
  return requestJson<IngestAcceptedResponse>('/ingest', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function askQuestion(
  question: string,
  signal?: AbortSignal,
): Promise<QueryResponse> {
  return requestJson<QueryResponse>('/query', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
    signal,
  })
}
