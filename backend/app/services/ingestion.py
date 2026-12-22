"""Accept notes and URLs, then fetch, chunk, embed, and store them."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.logging import log_event, request_id_ctx
from app.core.timing import elapsed_ms
from app.repositories.chunks import ChunkInsert, replace_item_chunks
from app.repositories.items import (
    get_item,
    insert_pending_item,
    mark_item_failed,
    mark_item_ready,
    update_item_content,
)
from app.repositories.sqlite import run_db
from app.services.chunker import chunk_text
from app.services.embedder import EmbeddingError, embed_documents
from app.services.url_fetcher import UrlFetchError, fetch_url_text

logger = logging.getLogger("app.ingestion")


class IngestionError(Exception):
    """Readable ingest failure stored on the item."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)

_TITLE_LIMIT = 80


async def accept_note(content: str, title: str | None) -> str:
    item_id = str(uuid.uuid4())
    resolved_title = _note_title(content, title)
    await run_db(
        insert_pending_item,
        item_id,
        "note",
        resolved_title,
        None,
        content,
        _utc_now(),
    )
    log_event(logger, "ingest_accepted", item_id=item_id, source_type="note")
    return item_id


async def accept_url(url: str) -> str:
    item_id = str(uuid.uuid4())
    hostname = urlparse(url).hostname or url
    # raw_content is required by the schema, so URL items start empty and
    # are filled after a successful fetch.
    await run_db(
        insert_pending_item,
        item_id,
        "url",
        hostname,
        url,
        "",
        _utc_now(),
    )
    log_event(logger, "ingest_accepted", item_id=item_id, source_type="url")
    return item_id


async def process_ingested_item(item_id: str, request_id: str) -> None:
    token = request_id_ctx.set(request_id)
    started = time.perf_counter()
    try:
        item = await run_db(get_item, item_id)
        if item is None:
            log_event(
                logger,
                "ingest_missing_item",
                level=logging.ERROR,
                item_id=item_id,
            )
            return

        text = item.raw_content
        title = item.title
        if item.source_type == "url":
            text = await _fetch_and_store_url(item_id, item.url or "")
            # Fetch can replace the hostname placeholder with the page title.
            refreshed = await run_db(get_item, item_id)
            if refreshed is not None:
                title = refreshed.title

        chunks = await _chunk_item(item_id, text)
        embeddings = await _embed_item(item_id, chunks, title)
        await _store_chunks(item_id, chunks, embeddings)
        await run_db(mark_item_ready, item_id)
        log_event(
            logger,
            "ingest_ready",
            item_id=item_id,
            duration_ms=elapsed_ms(started),
            chunk_count=len(chunks),
        )
    except (UrlFetchError, EmbeddingError, IngestionError) as exc:
        await _fail_item(item_id, exc.message, started)
    except Exception:
        log_event(
            logger,
            "ingest_failed",
            level=logging.ERROR,
            item_id=item_id,
            duration_ms=elapsed_ms(started),
            chunk_count=0,
            exc_info=True,
        )
        await run_db(
            mark_item_failed,
            item_id,
            "Processing failed unexpectedly. Add this item again.",
        )
        raise
    finally:
        request_id_ctx.reset(token)


async def _fetch_and_store_url(item_id: str, url: str) -> str:
    started = time.perf_counter()
    page = await fetch_url_text(url)
    title = page.title or (urlparse(url).hostname or url)
    await run_db(update_item_content, item_id, title, page.text)
    log_event(
        logger,
        "ingest_fetched",
        item_id=item_id,
        duration_ms=elapsed_ms(started),
        extracted_chars=len(page.text),
        chunk_count=0,
    )
    return page.text


async def _chunk_item(item_id: str, text: str) -> list[str]:
    started = time.perf_counter()
    settings = get_settings()
    chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
    if not chunks:
        raise IngestionError(
            "No text was available to index. Add the item again with readable content."
        )
    log_event(
        logger,
        "ingest_chunked",
        item_id=item_id,
        duration_ms=elapsed_ms(started),
        chunk_count=len(chunks),
    )
    return chunks


async def _embed_item(item_id: str, chunks: list[str], title: str) -> list[bytes]:
    started = time.perf_counter()
    # Titles often hold the only name or identifier. Embedding them with the
    # chunk lets a query match that label. Stored and displayed text stays the
    # raw chunk so citations never show the title prefix.
    embed_texts = [_embed_text(title, chunk) for chunk in chunks]
    embeddings = await embed_documents(embed_texts)
    log_event(
        logger,
        "ingest_embedded",
        item_id=item_id,
        duration_ms=elapsed_ms(started),
        chunk_count=len(chunks),
    )
    return embeddings


def _embed_text(title: str, chunk: str) -> str:
    stripped = title.strip()
    if not stripped:
        return chunk
    return f"{stripped}\n\n{chunk}"


async def _store_chunks(item_id: str, chunks: list[str], embeddings: list[bytes]) -> None:
    started = time.perf_counter()
    settings = get_settings()
    records = [
        ChunkInsert(
            id=str(uuid.uuid4()),
            item_id=item_id,
            position=position,
            text=chunk,
            embedding=embedding,
            embedding_model=settings.embedding_model,
        )
        for position, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True))
    ]
    await run_db(replace_item_chunks, item_id, records)
    log_event(
        logger,
        "ingest_stored",
        item_id=item_id,
        duration_ms=elapsed_ms(started),
        chunk_count=len(records),
    )


async def _fail_item(item_id: str, message: str, started: float) -> None:
    await run_db(mark_item_failed, item_id, message)
    log_event(
        logger,
        "ingest_failed",
        level=logging.WARNING,
        item_id=item_id,
        duration_ms=elapsed_ms(started),
        chunk_count=0,
    )


def _note_title(content: str, title: str | None) -> str:
    if title and title.strip():
        return title.strip()
    first_line = next((line.strip() for line in content.splitlines() if line.strip()), "")
    if not first_line:
        return "Untitled note"
    if len(first_line) <= _TITLE_LIMIT:
        return first_line
    return first_line[: _TITLE_LIMIT - 1] + "…"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
