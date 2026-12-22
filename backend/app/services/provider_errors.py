"""Map OpenAI-compatible provider failures to HTTP status, code, and message."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    NotFoundError,
    RateLimitError,
)

from app.core.config import Settings

ProviderKind = Literal["embedding", "llm"]


@dataclass(frozen=True)
class ProviderFailure:
    status_code: int
    code: str
    message: str


class ProviderError(Exception):
    """Raised when an embedding or chat provider call fails."""

    def __init__(self, failure: ProviderFailure) -> None:
        self.failure = failure
        super().__init__(failure.message)


def map_provider_error(
    exc: Exception,
    *,
    kind: ProviderKind,
    settings: Settings,
) -> ProviderFailure:
    label = "embedding" if kind == "embedding" else "chat"
    base_url = (
        settings.embedding_base_url if kind == "embedding" else settings.llm_base_url
    )
    model = settings.embedding_model if kind == "embedding" else settings.llm_model
    key_name = "EMBEDDING_API_KEY" if kind == "embedding" else "LLM_API_KEY"
    timeout_name = (
        "EMBEDDING_TIMEOUT_SECONDS" if kind == "embedding" else "LLM_TIMEOUT_SECONDS"
    )

    if isinstance(exc, APITimeoutError):
        return ProviderFailure(
            status_code=504,
            code="provider_timeout",
            message=f"The {label} request timed out. Retry, or raise {timeout_name}.",
        )
    if isinstance(exc, APIConnectionError):
        return ProviderFailure(
            status_code=503,
            code="provider_unreachable",
            message=(
                f"Could not reach the {label} provider at {base_url}. Is Ollama running?"
            ),
        )
    if isinstance(exc, RateLimitError):
        return ProviderFailure(
            status_code=429,
            code="rate_limited",
            message=f"The {label} provider rate-limited the request. Wait and retry.",
        )
    if isinstance(exc, AuthenticationError):
        return ProviderFailure(
            status_code=502,
            code="bad_provider_response",
            message=f"The {label} provider rejected the API key. Check {key_name} and retry.",
        )
    if isinstance(exc, NotFoundError):
        return ProviderFailure(
            status_code=502,
            code="bad_provider_response",
            message=(
                f"{label.capitalize()} model '{model}' was not found. "
                f"If you use Ollama, run: ollama pull {model}"
            ),
        )
    if isinstance(exc, APIStatusError):
        return ProviderFailure(
            status_code=502,
            code="bad_provider_response",
            message=(
                f"The {label} provider returned HTTP {exc.status_code}. "
                "Retry, and check the provider logs."
            ),
        )
    return ProviderFailure(
        status_code=502,
        code="bad_provider_response",
        message=(
            f"The {label} provider failed. Retry, and check the model and provider logs."
        ),
    )
