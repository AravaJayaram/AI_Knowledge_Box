"""FastAPI application factory and process entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.ingest import router as ingest_router
from app.api.items import router as items_router
from app.api.query import router as query_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestLoggingMiddleware, configure_logging, log_event
from app.services.items import prepare_database

logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    await prepare_database()
    yield


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()

    app = FastAPI(title="AI Knowledge Inbox", lifespan=lifespan)
    app.add_middleware(RequestLoggingMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(items_router)
    app.include_router(ingest_router)
    app.include_router(query_router)

    # Log provider targets and model names only. API keys stay out of logs.
    log_event(
        logger,
        "app_started",
        llm_base_url=settings.llm_base_url,
        llm_model=settings.llm_model,
        embedding_base_url=settings.embedding_base_url,
        embedding_model=settings.embedding_model,
        db_path=str(settings.resolved_db_path),
    )
    return app


app = create_app()
