"""Item listing logic, including list previews derived from stored content."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from app.core.logging import log_event
from app.repositories.items import fail_stale_pending_items, list_items_newest_first
from app.repositories.schema import initialize_schema
from app.repositories.sqlite import run_db

logger = logging.getLogger("app.items")

# Previews are for the inbox list only. 160 characters is enough to recognise
# an item without shipping the full note or page text on every list request.
_PREVIEW_LIMIT = 160


@dataclass(frozen=True)
class ItemSummary:
    id: str
    source_type: str
    title: str
    url: str | None
    preview: str
    status: str
    error: str | None
    chunk_count: int
    created_at: str


def make_preview(raw_content: str, limit: int = _PREVIEW_LIMIT) -> str:
    collapsed = " ".join(raw_content.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


async def prepare_database() -> None:
    started = time.perf_counter()
    await run_db(initialize_schema)
    failed_count = await run_db(fail_stale_pending_items)
    log_event(
        logger,
        "database_ready",
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
        stale_pending_failed=failed_count,
    )


async def list_item_summaries() -> list[ItemSummary]:
    started = time.perf_counter()
    records = await run_db(list_items_newest_first)
    summaries = [
        ItemSummary(
            id=record.id,
            source_type=record.source_type,
            title=record.title,
            url=record.url,
            preview=make_preview(record.raw_content),
            status=record.status,
            error=record.error,
            chunk_count=record.chunk_count,
            created_at=record.created_at,
        )
        for record in records
    ]
    log_event(
        logger,
        "items_listed",
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
        item_count=len(summaries),
    )
    return summaries
