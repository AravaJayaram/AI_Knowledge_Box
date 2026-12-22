"""Create normalised document and query embeddings through the OpenAI-compatible API."""

from __future__ import annotations

import numpy as np
from openai import AsyncOpenAI

from app.core.config import get_settings
from app.services.provider_errors import ProviderError, map_provider_error

# Small batches keep Ollama requests bounded. Larger batches are faster but
# more likely to hit local memory or timeout limits on a laptop.
_EMBEDDING_BATCH_SIZE = 16


class EmbeddingError(Exception):
    """Readable embedding-provider failure stored on the item."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


async def embed_documents(texts: list[str]) -> list[bytes]:
    if not texts:
        return []

    try:
        vectors = await _embed_texts(texts)
    except ProviderError as exc:
        raise EmbeddingError(exc.failure.message) from exc
    except EmbeddingError:
        raise
    return [_vector_to_blob(vector) for vector in vectors]


async def embed_query(question: str) -> np.ndarray:
    settings = get_settings()
    # Qwen embedding models expect the instruct prefix on queries only.
    prefixed = f"{settings.embedding_query_prefix}{question}"
    vectors = await _embed_texts([prefixed])
    return vectors[0]


async def _embed_texts(texts: list[str]) -> list[np.ndarray]:
    settings = get_settings()
    vectors: list[np.ndarray] = []
    async with AsyncOpenAI(
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        timeout=settings.embedding_timeout_seconds,
    ) as client:
        for start in range(0, len(texts), _EMBEDDING_BATCH_SIZE):
            batch = texts[start : start + _EMBEDDING_BATCH_SIZE]
            try:
                # Documents are embedded without EMBEDDING_QUERY_PREFIX.
                # Query embedding adds that prefix in embed_query().
                response = await client.embeddings.create(
                    model=settings.embedding_model,
                    input=batch,
                )
            except Exception as exc:
                raise ProviderError(
                    map_provider_error(exc, kind="embedding", settings=settings)
                ) from exc

            ordered = sorted(response.data, key=lambda item: item.index)
            if len(ordered) != len(batch):
                raise EmbeddingError(
                    "The embedding provider returned a different number of vectors "
                    "than requested. Retry, and check the embedding model."
                )
            for item in ordered:
                vectors.append(_normalise(item.embedding))
    return vectors


def _normalise(embedding: list[float]) -> np.ndarray:
    vector = np.asarray(embedding, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if norm == 0.0:
        raise EmbeddingError(
            "The embedding provider returned a zero vector. Retry with a different model."
        )
    return (vector / norm).astype(np.float32)


def _vector_to_blob(vector: np.ndarray) -> bytes:
    return vector.astype(np.float32).tobytes()
