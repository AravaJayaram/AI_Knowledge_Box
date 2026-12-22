"""SQLite connection helper. Each call opens a short-lived connection."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from app.core.config import get_settings

T = TypeVar("T")


def connect_db(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_settings().resolved_db_path
    path.parent.mkdir(parents=True, exist_ok=True)

    # timeout waits on a locked database instead of failing immediately.
    # Local writes are short, so a few seconds is enough without hanging requests.
    connection = sqlite3.connect(path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    # WAL lets GET /items read while a later ingest write is in progress.
    # The tradeoff is extra -wal/-shm files beside the database.
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


async def run_db(operation: Callable[..., T], *args: object) -> T:
    # sqlite3 is blocking; keep it off the event loop so /health stays responsive.
    return await asyncio.to_thread(operation, *args)
