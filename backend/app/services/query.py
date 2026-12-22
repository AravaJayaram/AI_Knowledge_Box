"""Answer a question from saved chunks and clean invalid citations."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Literal

from app.core.errors import AppError
from app.core.logging import log_event
from app.services.llm import generate_answer
from app.services.prompt import UNKNOWN_ANSWER, build_messages
from app.services.provider_errors import ProviderError
from app.services.retriever import RetrievedSource, retrieve_sources

logger = logging.getLogger("app.query")

_CITATION_RE = re.compile(r"\[(\d+)\]")


@dataclass(frozen=True)
class QuerySource:
    n: int
    item_id: str
    title: str
    url: str | None
    source_type: Literal["note", "url"]
    snippet: str
    text: str
    score: float


@dataclass(frozen=True)
class QueryResult:
    answer: str
    sources: list[QuerySource]
    cited: list[int]
    grounded: bool


async def answer_question(question: str) -> QueryResult:
    try:
        retrieval = await retrieve_sources(question)
        if not retrieval.sources:
            log_event(
                logger,
                "query_skipped_generation",
                embedding_ms=retrieval.embedding_ms,
                search_ms=retrieval.search_ms,
                generation_ms=0.0,
                reason="no_chunk_above_min_score",
            )
            return QueryResult(
                answer=UNKNOWN_ANSWER, sources=[], cited=[], grounded=False
            )

        generation_started = time.perf_counter()
        raw_answer = await generate_answer(build_messages(question, retrieval.sources))
        generation_ms = round((time.perf_counter() - generation_started) * 1000, 2)
    except ProviderError as exc:
        raise AppError(
            code=exc.failure.code,
            message=exc.failure.message,
            status_code=exc.failure.status_code,
        ) from exc

    answer, cited = _clean_citations(raw_answer, retrieval.sources)
    log_event(
        logger,
        "query_answered",
        embedding_ms=retrieval.embedding_ms,
        search_ms=retrieval.search_ms,
        generation_ms=generation_ms,
        source_count=len(retrieval.sources),
        cited=cited,
    )
    return QueryResult(
        answer=answer,
        sources=[
            QuerySource(
                n=source.n,
                item_id=source.item_id,
                title=source.title,
                url=source.url,
                source_type=source.source_type,
                snippet=source.snippet,
                text=source.text,
                score=source.score,
            )
            for source in retrieval.sources
        ],
        cited=cited,
        grounded=True,
    )


def _clean_citations(
    answer: str, sources: list[RetrievedSource]
) -> tuple[str, list[int]]:
    valid = {source.n for source in sources}
    cited: list[int] = []
    invalid: list[int] = []

    def replace(match: re.Match[str]) -> str:
        number = int(match.group(1))
        if number in valid:
            if number not in cited:
                cited.append(number)
            return match.group(0)
        invalid.append(number)
        return ""

    cleaned = _CITATION_RE.sub(replace, answer)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" +([.,;:])", r"\1", cleaned).strip()
    if invalid:
        log_event(
            logger,
            "query_invalid_citations_removed",
            level=logging.WARNING,
            invalid_citations=invalid,
            valid_sources=sorted(valid),
        )
    return cleaned, cited
