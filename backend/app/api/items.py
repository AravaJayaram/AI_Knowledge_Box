"""Item HTTP routes. Listing is delegated to the item service."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.items import list_item_summaries

router = APIRouter()


class ItemSummaryResponse(BaseModel):
    id: str
    source_type: Literal["note", "url"]
    title: str
    url: str | None
    preview: str
    status: Literal["pending", "ready", "failed"]
    error: str | None
    chunk_count: int
    created_at: str


class ItemListResponse(BaseModel):
    items: list[ItemSummaryResponse]


@router.get("/items", response_model=ItemListResponse)
async def get_items() -> ItemListResponse:
    summaries = await list_item_summaries()
    return ItemListResponse(
        items=[
            ItemSummaryResponse(
                id=summary.id,
                source_type=summary.source_type,
                title=summary.title,
                url=summary.url,
                preview=summary.preview,
                status=summary.status,
                error=summary.error,
                chunk_count=summary.chunk_count,
                created_at=summary.created_at,
            )
            for summary in summaries
        ]
    )
