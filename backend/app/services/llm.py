"""Call the chat model that writes a grounded answer."""

from __future__ import annotations

from openai import AsyncOpenAI

from app.core.config import get_settings
from app.services.provider_errors import ProviderError, ProviderFailure, map_provider_error

# Low temperature keeps answers close to the retrieved sources. The tradeoff is
# less paraphrasing when the sources are awkwardly worded.
_TEMPERATURE = 0.1


async def generate_answer(messages: list[dict[str, str]]) -> str:
    settings = get_settings()
    request_kwargs: dict[str, object] = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": _TEMPERATURE,
    }
    if settings.llm_reasoning_effort_param is not None:
        request_kwargs["reasoning_effort"] = settings.llm_reasoning_effort_param

    # Do not retry chat generation. A timed-out local completion is usually
    # still running or still loading, so a second call waits for the same work
    # again. Embedding retries stay enabled because those calls are short.
    async with AsyncOpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
    ) as client:
        try:
            response = await client.chat.completions.create(**request_kwargs)
        except Exception as exc:
            raise ProviderError(
                map_provider_error(exc, kind="llm", settings=settings)
            ) from exc

    if not response.choices:
        raise ProviderError(
            ProviderFailure(
                status_code=502,
                code="bad_provider_response",
                message="The chat provider returned no choices. Retry the question.",
            )
        )

    content = response.choices[0].message.content
    if content is None or not str(content).strip():
        raise ProviderError(
            ProviderFailure(
                status_code=502,
                code="bad_provider_response",
                message="The chat provider returned an empty answer. Retry the question.",
            )
        )
    return str(content).strip()
