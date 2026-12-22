"""Item persistence. All item SQL stays in this module."""

from __future__ import annotations

from dataclasses import dataclass

from app.repositories.sqlite import connect_db

# Shown after a restart because this process has no background worker to resume
# an interrupted ingest. Asking the user to add the item again is safer than
# leaving it pending forever or guessing that a partial write finished.
STALE_PENDING_ERROR = (
    "Processing was interrupted because the server restarted. Add this item again."
)


@dataclass(frozen=True)
class ItemListRecord:
    id: str
    source_type: str
    title: str
    url: str | None
    raw_content: str
    status: str
    error: str | None
    chunk_count: int
    created_at: str


@dataclass(frozen=True)
class ItemRecord:
    id: str
    source_type: str
    title: str
    url: str | None
    raw_content: str
    status: str
    error: str | None
    created_at: str


def list_items_newest_first() -> list[ItemListRecord]:
    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT
                items.id,
                items.source_type,
                items.title,
                items.url,
                items.raw_content,
                items.status,
                items.error,
                items.created_at,
                COUNT(chunks.id) AS chunk_count
            FROM items
            LEFT JOIN chunks ON chunks.item_id = items.id
            GROUP BY items.id
            ORDER BY items.created_at DESC, items.id DESC
            """
        ).fetchall()
    finally:
        connection.close()

    return [
        ItemListRecord(
            id=row["id"],
            source_type=row["source_type"],
            title=row["title"],
            url=row["url"],
            raw_content=row["raw_content"],
            status=row["status"],
            error=row["error"],
            chunk_count=int(row["chunk_count"]),
            created_at=row["created_at"],
        )
        for row in rows
    ]


def fail_stale_pending_items() -> int:
    connection = connect_db()
    try:
        cursor = connection.execute(
            """
            UPDATE items
            SET status = ?, error = ?
            WHERE status = ?
            """,
            ("failed", STALE_PENDING_ERROR, "pending"),
        )
        connection.commit()
        return int(cursor.rowcount)
    finally:
        connection.close()


def insert_pending_item(
    item_id: str,
    source_type: str,
    title: str,
    url: str | None,
    raw_content: str,
    created_at: str,
) -> None:
    connection = connect_db()
    try:
        connection.execute(
            """
            INSERT INTO items (
                id, source_type, title, url, raw_content, status, error, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item_id, source_type, title, url, raw_content, "pending", None, created_at),
        )
        connection.commit()
    finally:
        connection.close()


def get_item(item_id: str) -> ItemRecord | None:
    connection = connect_db()
    try:
        row = connection.execute(
            """
            SELECT id, source_type, title, url, raw_content, status, error, created_at
            FROM items
            WHERE id = ?
            """,
            (item_id,),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        return None
    return ItemRecord(
        id=row["id"],
        source_type=row["source_type"],
        title=row["title"],
        url=row["url"],
        raw_content=row["raw_content"],
        status=row["status"],
        error=row["error"],
        created_at=row["created_at"],
    )


def update_item_content(item_id: str, title: str, raw_content: str) -> None:
    connection = connect_db()
    try:
        connection.execute(
            """
            UPDATE items
            SET title = ?, raw_content = ?
            WHERE id = ?
            """,
            (title, raw_content, item_id),
        )
        connection.commit()
    finally:
        connection.close()


def mark_item_ready(item_id: str) -> None:
    connection = connect_db()
    try:
        connection.execute(
            """
            UPDATE items
            SET status = ?, error = ?
            WHERE id = ?
            """,
            ("ready", None, item_id),
        )
        connection.commit()
    finally:
        connection.close()


def mark_item_failed(item_id: str, error: str) -> None:
    connection = connect_db()
    try:
        connection.execute(
            """
            UPDATE items
            SET status = ?, error = ?
            WHERE id = ?
            """,
            ("failed", error, item_id),
        )
        connection.commit()
    finally:
        connection.close()
