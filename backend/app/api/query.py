"""Query HTTP route. Validation and response shaping stay in this module."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from app.services.query import answer_question

router = APIRouter()

# Questions longer than this rarely help retrieval and inflate the prompt.
_MAX_QUESTION_CHARS = 2_000


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=_MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("question must not be empty")
        return stripped


class QuerySourceResponse(BaseModel):
    n: int
    item_id: str
    title: str
    url: str | None
    source_type: Literal["note", "url"]
    snippet: str
    score: float


class QueryResponse(BaseModel):
    answer: str
    sources: list[QuerySourceResponse]
    cited: list[int]
    grounded: bool


@router.post("/query", response_model=QueryResponse)
async def post_query(payload: QueryRequest) -> QueryResponse:
    result = await answer_question(payload.question)
    return QueryResponse(
        answer=result.answer,
        sources=[
            QuerySourceResponse(
                n=source.n,
                item_id=source.item_id,
                title=source.title,
                url=source.url,
                source_type=source.source_type,
                snippet=source.snippet,
                score=source.score,
            )
            for source in result.sources
        ],
        cited=result.cited,
        grounded=result.grounded,
    )
