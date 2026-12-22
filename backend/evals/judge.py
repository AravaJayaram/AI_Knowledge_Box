"""LLM faithfulness judge for eval answers. Not used by the API."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from openai import AsyncOpenAI

from app.core.config import get_settings

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)

_SYSTEM_PROMPT = """You judge whether an answer is fully supported by the given sources.
Return only JSON with this shape:
{"supported": true, "unsupported_claims": []}
Set supported to false when any claim in the answer is missing from the sources.
List each unsupported claim as a short string. Do not use outside knowledge."""


@dataclass(frozen=True)
class JudgeConfig:
    base_url: str
    api_key: str
    model: str
    timeout_seconds: float
    reasoning_effort: str | None


@dataclass(frozen=True)
class JudgeResult:
    supported: bool
    unsupported_claims: list[str]
    raw: str


def load_judge_config() -> JudgeConfig:
    settings = get_settings()
    # JUDGE_* is optional so a stronger model can score answers without
    # changing the model that produced them. Unset values fall back to LLM_*.
    reasoning = os.environ.get("JUDGE_REASONING_EFFORT", settings.llm_reasoning_effort)
    stripped = reasoning.strip()
    timeout_raw = os.environ.get("JUDGE_TIMEOUT_SECONDS")
    timeout = float(timeout_raw) if timeout_raw else settings.llm_timeout_seconds
    return JudgeConfig(
        base_url=os.environ.get("JUDGE_BASE_URL", settings.llm_base_url),
        api_key=os.environ.get("JUDGE_API_KEY", settings.llm_api_key),
        model=os.environ.get("JUDGE_MODEL", settings.llm_model),
        timeout_seconds=timeout,
        reasoning_effort=stripped or None,
    )


async def judge_answer(sources_text: str, answer: str) -> JudgeResult:
    config = load_judge_config()
    user_prompt = (
        "Sources:\n"
        f"{sources_text}\n\n"
        "Answer:\n"
        f"{answer}\n\n"
        "Return only the JSON object."
    )
    request_kwargs: dict[str, object] = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0,
    }
    if config.reasoning_effort is not None:
        request_kwargs["reasoning_effort"] = config.reasoning_effort

    async with AsyncOpenAI(
        base_url=config.base_url,
        api_key=config.api_key,
        timeout=config.timeout_seconds,
    ) as client:
        response = await client.chat.completions.create(**request_kwargs)

    if not response.choices:
        raise RuntimeError("The judge returned no choices.")
    content = response.choices[0].message.content
    if content is None or not str(content).strip():
        raise RuntimeError("The judge returned an empty response.")
    raw = str(content).strip()
    parsed = _parse_judge_json(raw)
    return JudgeResult(
        supported=parsed["supported"],
        unsupported_claims=parsed["unsupported_claims"],
        raw=raw,
    )


def _parse_judge_json(raw: str) -> dict[str, object]:
    candidate = raw
    fenced = _JSON_FENCE_RE.search(raw)
    if fenced:
        candidate = fenced.group(1).strip()
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"The judge did not return JSON: {raw}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"The judge JSON was not an object: {raw}")
    supported = payload.get("supported")
    claims = payload.get("unsupported_claims")
    if not isinstance(supported, bool):
        raise RuntimeError(f"The judge JSON missed a boolean supported field: {raw}")
    if not isinstance(claims, list) or not all(isinstance(item, str) for item in claims):
        raise RuntimeError(
            f"The judge JSON missed a string list unsupported_claims field: {raw}"
        )
    return {"supported": supported, "unsupported_claims": claims}
