"""Exact cosine retrieval over SQLite-stored chunk embeddings."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import log_event
from app.core.timing import elapsed_ms
from app.repositories.chunks import (
    SearchableChunk,
    count_ready_chunks_excluding_model,
    list_embedding_models,
    list_ready_chunks_for_model,
)
from app.repositories.sqlite import run_db
from app.services.embedder import EmbeddingError, embed_query
from app.services.provider_errors import ProviderError, ProviderFailure

logger = logging.getLogger("app.retriever")

# SQLite plus exact cosine search is enough for a local single-user inbox:
# the corpus stays small, scores are deterministic, and there is no extra
# vector service to run. The tradeoff is a linear scan as the chunk count grows.
#
# TOP_K=5 keeps the prompt short enough for a local chat model while still
# covering a few neighbouring chunks. Raising K adds recall and also noise.
#
# Move to an ANN index when exact search becomes slow, typically well beyond
# tens of thousands of chunks. Add hybrid search when keyword or part-number
# matches matter more than semantic similarity. Add a reranker when the top
# candidates are relevant but ordered poorly.

_SNIPPET_LIMIT = 240


@dataclass(frozen=True)
class RetrievedSource:
    n: int
    chunk_id: str
    item_id: str
    title: str
    url: str | None
    source_type: Literal["note", "url"]
    snippet: str
    text: str
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    sources: list[RetrievedSource]
    embedding_ms: float
    search_ms: float


async def retrieve_sources(question: str) -> RetrievalResult:
    settings = get_settings()
    models = await run_db(list_embedding_models)
    if models and settings.embedding_model not in models:
        raise AppError(
            code="embedding_model_mismatch",
            message=(
                "Saved chunks were embedded with a different model "
                f"({', '.join(models)}). Re-add the items so they can be "
                f"indexed with {settings.embedding_model}."
            ),
            status_code=409,
        )

    # Mixed corpora appear after EMBEDDING_MODEL changes and only some items
    # are re-added. Search stays on the current model so cosine scores remain
    # comparable. A 409 would hide still-valid current-model chunks; scoring
    # vectors from another model would make those scores meaningless.
    if models and any(model != settings.embedding_model for model in models):
        skipped_count = await run_db(
            count_ready_chunks_excluding_model, settings.embedding_model
        )
        if skipped_count:
            log_event(
                logger,
                "query_skipped_other_embedding_models",
                level=logging.WARNING,
                skipped_chunks=skipped_count,
                embedding_model=settings.embedding_model,
                other_models=[
                    model for model in models if model != settings.embedding_model
                ],
            )

    embedding_started = time.perf_counter()
    try:
        query_vector = await embed_query(question)
    except ProviderError:
        raise
    except EmbeddingError as exc:
        raise ProviderError(
            ProviderFailure(
                status_code=502,
                code="bad_provider_response",
                message=exc.message,
            )
        ) from exc
    embedding_ms = elapsed_ms(embedding_started)

    search_started = time.perf_counter()
    chunks = await run_db(list_ready_chunks_for_model, settings.embedding_model)
    ranked = await asyncio.to_thread(
        _rank_chunks,
        query_vector,
        chunks,
        settings.top_k,
        settings.min_score,
    )
    search_ms = elapsed_ms(search_started)

    sources = [
        RetrievedSource(
            n=index,
            chunk_id=chunk.id,
            item_id=chunk.item_id,
            title=chunk.title,
            url=chunk.url,
            source_type=_as_source_type(chunk.source_type),
            snippet=_snippet(chunk.text),
            text=chunk.text,
            score=round(score, 4),
        )
        for index, (chunk, score) in enumerate(ranked, start=1)
    ]
    log_event(
        logger,
        "query_retrieved",
        embedding_ms=embedding_ms,
        search_ms=search_ms,
        chunk_ids=[source.chunk_id for source in sources],
        scores=[source.score for source in sources],
        top_k=settings.top_k,
        min_score=settings.min_score,
    )
    return RetrievalResult(
        sources=sources,
        embedding_ms=embedding_ms,
        search_ms=search_ms,
    )


def _rank_chunks(
    query_vector: np.ndarray,
    chunks: list[SearchableChunk],
    top_k: int,
    min_score: float,
) -> list[tuple[SearchableChunk, float]]:
    if not chunks:
        return []

    matrix = np.vstack([_blob_to_vector(chunk.embedding) for chunk in chunks])
    if matrix.shape[1] != query_vector.shape[0]:
        raise AppError(
            code="embedding_dimension_mismatch",
            message=(
                "Stored embeddings do not match the current embedding model. "
                "Re-add the items and retry."
            ),
            status_code=409,
        )

    # Vectors are stored L2-normalised, so cosine similarity is the dot product.
    scores = matrix @ query_vector
    order = np.argsort(scores)[::-1]
    ranked: list[tuple[SearchableChunk, float]] = []
    for index in order:
        score = float(scores[index])
        if score < min_score:
            continue
        ranked.append((chunks[int(index)], score))
        if len(ranked) == top_k:
            break
    return ranked


def _blob_to_vector(blob: bytes) -> np.ndarray:
    vector = np.frombuffer(blob, dtype=np.float32)
    if vector.size == 0:
        raise AppError(
            code="invalid_embedding",
            message="A stored chunk embedding is empty. Re-add the item and retry.",
            status_code=409,
        )
    return vector


def _as_source_type(value: str) -> Literal["note", "url"]:
    if value == "url":
        return "url"
    return "note"


def _snippet(text: str) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= _SNIPPET_LIMIT:
        return collapsed
    return collapsed[: _SNIPPET_LIMIT - 1] + "…"
