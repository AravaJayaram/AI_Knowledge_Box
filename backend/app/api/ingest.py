"""Ingest HTTP route. Validation and the 202 response stay in this module."""

from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, Field, field_validator

from app.services.ingestion import accept_note, accept_url, process_ingested_item

router = APIRouter()

# Notes are stored as-is. 100_000 characters is large enough for local notes
# and small enough to chunk and embed on a laptop without a special path.
_MAX_NOTE_CHARS = 100_000


class NoteIngestRequest(BaseModel):
    type: Literal["note"]
    content: str = Field(min_length=1, max_length=_MAX_NOTE_CHARS)
    title: str | None = None

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be empty")
        return value


class UrlIngestRequest(BaseModel):
    type: Literal["url"]
    url: str

    @field_validator("url")
    @classmethod
    def url_must_be_http(cls, value: str) -> str:
        stripped = value.strip()
        parsed = urlparse(stripped)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an http or https URL with a host")
        return stripped


IngestRequest = Annotated[
    NoteIngestRequest | UrlIngestRequest,
    Field(discriminator="type"),
]


class IngestAcceptedResponse(BaseModel):
    id: str
    status: Literal["pending"]


@router.post("/ingest", response_model=IngestAcceptedResponse, status_code=202)
async def post_ingest(
    payload: IngestRequest,
    background_tasks: BackgroundTasks,
    request: Request,
) -> IngestAcceptedResponse:
    if payload.type == "note":
        item_id = await accept_note(payload.content, payload.title)
    else:
        item_id = await accept_url(payload.url)

    request_id = getattr(request.state, "request_id", "-")
    background_tasks.add_task(process_ingested_item, item_id, request_id)
    return IngestAcceptedResponse(id=item_id, status="pending")
