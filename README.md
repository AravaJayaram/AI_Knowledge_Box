# AI Knowledge Inbox

Single-user local app: save notes and URLs, then ask questions over them. FastAPI stores items and chunk embeddings in SQLite, retrieves with NumPy cosine similarity, and answers with an OpenAI-compatible chat model. The default provider is Ollama.

SQLite is an on-disk file at `backend/data/knowledge.db`.

## Setup

From a fresh clone. This setup was verified with Python 3.13.13 and Node 26.0.0.

1. Install [Ollama](https://ollama.com) and start it (`ollama serve` if it is not already running).
2. Pull the default models:

```bash
ollama pull qwen3.5:9b
ollama pull qwen3-embedding:0.6b
```

The backend does not set Ollama `num_ctx`. Ollama uses the model default. The chat prompt is the system text, up to `TOP_K` chunks of about `CHUNK_SIZE` characters, and the question. If Ollama truncates that prompt, raise the model context length in Ollama.

3. Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
cd backend
../.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

4. Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the URL Vite prints in the terminal. The UI calls `/api/...`; Vite proxies that to `http://127.0.0.1:8000` and strips `/api`. `GET /health` returns `{"status":"ok"}`.

The first request after startup is slow while Ollama loads the chat model.

Document chunks are embedded as `"<title>\n\n<chunk>"` when the item has a title. Stored and displayed chunk text stays the raw chunk. Re-add existing items after this change so their vectors include the title.

## Hosted OpenAI-compatible provider

Edit `backend/.env`. LLM and embedding settings are independent; both must speak the OpenAI API.

```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-your-key
LLM_MODEL=gpt-4o-mini
LLM_REASONING_EFFORT=
LLM_TIMEOUT_SECONDS=60

EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_API_KEY=sk-your-key
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_QUERY_PREFIX=
EMBEDDING_TIMEOUT_SECONDS=30
```

Leave `LLM_REASONING_EFFORT` empty so the client omits that field; some hosted APIs reject it. Clear `EMBEDDING_QUERY_PREFIX` unless the embedding model expects the Qwen instruct prefix.

Changing `EMBEDDING_MODEL` after items are saved means re-adding those items. Stored vectors are tagged with the model that produced them. Query returns 409 when every saved chunk belongs to a different model, or when vector dimensions no longer match. If some chunks already use the current model and others do not, query searches only the current-model chunks, skips the rest, and logs a warning with the skipped chunk count. There is no re-embed or delete endpoint.

Restart the backend after changing `.env`.

## API

Backend routes have no `/api` prefix. Every response includes `X-Request-ID`. Errors use:

```json
{"error": {"code": "...", "message": "...", "request_id": "..."}}
```

### `POST /ingest`

Accepts a note or URL, stores a pending item, and processes it in the background.

Note:

```bash
curl -sS -X POST http://127.0.0.1:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"type":"note","title":"France facts","content":"Paris is the capital of France."}'
```

URL:

```bash
curl -sS -X POST http://127.0.0.1:8000/ingest \
  -H 'Content-Type: application/json' \
  -d '{"type":"url","url":"https://example.com"}'
```

`202`:

```json
{"id": "074598d0-d53a-4de4-8f10-b3827230004d", "status": "pending"}
```

`202` means the item was accepted. Fetch, chunk, embed, or empty-text failures are stored on the item as `status: "failed"` with an `error` string. Poll `GET /items`.

`422` for invalid payloads (empty note, non-http URL, missing `type`).

Notes are stored as given. URLs store extracted page text in `raw_content` after a successful fetch.

### `GET /items`

```bash
curl -sS http://127.0.0.1:8000/items
```

`200`, newest first:

```json
{
  "items": [
    {
      "id": "dcbda32e-e293-43bc-807c-7d73689957ac",
      "source_type": "note",
      "title": "France facts",
      "url": null,
      "preview": "Paris is the capital of France. The city is known for the Eiffel Tower.",
      "status": "ready",
      "error": null,
      "chunk_count": 1,
      "created_at": "2026-12-21T19:57:06.310029+00:00"
    }
  ]
}
```

`preview` is the first 160 characters of stored content. Full `raw_content` stays in SQLite.

### `POST /query`

```bash
curl -sS -X POST http://127.0.0.1:8000/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"What is the capital of France?"}'
```

`200`:

```json
{
  "answer": "Paris is the capital of France [1].",
  "sources": [
    {
      "n": 1,
      "item_id": "dcbda32e-e293-43bc-807c-7d73689957ac",
      "title": "France facts",
      "url": null,
      "source_type": "note",
      "snippet": "Paris is the capital of France. The city is known for the Eiffel Tower.",
      "score": 0.7077
    }
  ],
  "cited": [1],
  "grounded": true
}
```

If no ready chunk meets `MIN_SCORE`, the chat model is not called and the body is:

```json
{
  "answer": "I don't know based on your saved content.",
  "sources": [],
  "cited": [],
  "grounded": false
}
```

The UI shows `No relevant saved content found` when `grounded` is false.

`cited` lists the source numbers the answer actually referenced. The UI labels each returned source `cited` or `retrieved only`.

Other statuses: `422` empty question; `409` embedding model or dimension mismatch; `429` provider rate limit; `502` bad provider response, missing model, or rejected API key; `503` provider unreachable; `504` provider timeout. The answer is returned in one JSON body; the query path does not stream tokens.

## Design decisions

- Chunking: chose recursive paragraph/line/sentence/word splits over fixed windows, sentence-only splits, or semantic chunking because natural boundaries survive when they exist, unpunctuated notes still split, and ingest avoids extra embedding calls. Switch to semantic chunking when retrieval misses answers that sit across awkward character cuts.
- Vector store: chose SQLite plus exact NumPy cosine over an external vector database because the corpus is local and single-user, scores are deterministic, and there is no extra service. Switch to an ANN index when exact search is slow, typically well beyond tens of thousands of chunks.
- Local 9B model: chose Ollama `qwen3.5:9b` over a hosted chat model because the app runs offline with one SDK pointed at `localhost:11434`. Switch to a hosted model when answer quality or latency on this machine is not enough, using the `.env` variables above.
- Background tasks: chose FastAPI `BackgroundTasks` over a job queue because ingest is one process and the HTTP handler can return `202` immediately. Switch to a queue with retries when ingest must survive restarts or run on more than one worker.
- Streaming: chose a single JSON `/query` response over token streaming because the UI can wait for one answer and citation cleanup needs the full text. Switch to streaming when users need to read the answer before generation finishes.
- Top-k: chose `TOP_K=5` over a larger context window because the local chat model gets a short prompt that still covers neighbouring chunks. Switch by raising `TOP_K` when answers miss relevant passages that ranked just outside the top 5.

## Scale and production

Exact search loads every ready chunk for the current embedding model and scores it in memory. That is fine for a laptop inbox and gets slower as the chunk count grows. SQLite also serializes writes, so concurrent ingest and query will contend. In-process background tasks disappear on restart; leftover `pending` items are marked failed with “Add this item again.” URL fetch is limited to public HTML or plain text, 2 MB, 15 seconds, and five redirects.

Production changes that match those limits:

- Postgres with pgvector for durable storage and indexed nearest-neighbour search.
- A job queue with retries so ingest survives process death.
- Hybrid search when keywords, names, or identifiers matter more than embedding similarity.
- Reranking when the top candidates are relevant but ordered poorly.
- Auth, because the current API has none.
- Monitoring for request latency, provider errors, and ingest failure rates.
- Evals in CI so retrieval and citation quality are measured on every change.

`MIN_SCORE` defaults to `0.50`. That value sits in the gap from the first local eval, where the lowest answerable top score was `0.5768` and the highest unanswerable top score was `0.4643`. Raising it further would refuse more weak but still relevant matches. Lowering it would send more off-topic chunks to the model.

## Debugging

Every request gets a UUID. Read it from the `X-Request-ID` header or from `error.request_id`. Backend logs are JSON on stdout, one object per line, with `request_id` and `event`.

Save the uvicorn output, then grep that id:

```bash
# terminal already running uvicorn; copy X-Request-ID from the client or an error body
grep '71b88d25-2643-4667-a506-de774477b2bb' backend.log
```

Follow `http_request`, then ingest events (`ingest_accepted`, `ingest_fetched`, `ingest_chunked`, `ingest_embedded`, `ingest_stored`, `ingest_ready` / `ingest_failed`) or query events (`query_retrieved`, `query_skipped_generation`, `query_answered`). Logs omit API keys and full note or page text.

Common errors:

- `Could not reach the embedding/chat provider ... Is Ollama running?` (`503`): start Ollama and check `LLM_BASE_URL` / `EMBEDDING_BASE_URL`.
- `... model '...' was not found. If you use Ollama, run: ollama pull ...` (`502` on query; ingest marks the item failed).
- `The embedding/chat provider rejected the API key` (`502` on query).
- `Saved chunks were embedded with a different model`: re-add items after changing `EMBEDDING_MODEL`.
- `query_skipped_other_embedding_models` in the logs: some ready chunks were skipped because they were embedded with another model. Re-add those items.
- Item `failed` with a fetch message: localhost/private URLs are blocked; JavaScript-only pages need to be saved as notes.
- `Processing was interrupted because the server restarted`: add the item again.
- UI `Could not reach the API`: start the backend on port 8000.

## Evaluation

This extra local eval is optional. From `backend/`:

```bash
../.venv/bin/python -m evals.run
```

It ingests `evals/corpus.json` into a temporary database, then runs the real retriever and generator on `evals/golden.json`. It writes `evals/results.md` and `evals/review.csv`. The judge uses `LLM_*` by default; set `JUDGE_BASE_URL`, `JUDGE_API_KEY`, `JUDGE_MODEL`, `JUDGE_TIMEOUT_SECONDS`, or `JUDGE_REASONING_EFFORT` to score with a different model.

On 16 questions over 8 notes, with `MIN_SCORE=0.50`, `qwen3-embedding:0.6b`, answer model `qwen3.5:9b`, and judge `qwen3.5:9b`:

- Retrieval recall@5: 1.000 on 12 answerable questions
- Faithfulness: 1.000 (12/12 judged answers)
- Correct "I don't know" on unanswerable questions: 4/4
- Answerable questions wrongly refused: none

The score table is in `backend/evals/results.md`. A small local judge is imperfect; spot-check `backend/evals/review.csv` by hand.

## Limitations

Known limitations:

- No delete, edit, or re-embed. Failed or stale items stay in the list until the database file is removed.
- Mixed embedding models: if any chunk uses the current model, query searches only those chunks, skips the rest, and logs a warning with the skipped count.
- `MIN_SCORE=0.50` can still refuse a relevant match that scores just below the threshold, and can still admit a weak match that scores just above it.
- URL ingest keeps extracted text, not original HTML, and cannot read JavaScript-rendered pages.
- SSRF checks resolve DNS, then fetch; the TCP connection is not pinned to the address that was checked.
- Prompt rules tell the model to treat sources as data; that is not a hard filter.
- Ingest is in-process and has no retry.
- Query is not streamed.
