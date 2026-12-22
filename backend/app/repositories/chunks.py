"""Chunk persistence. Embeddings are stored as normalised float32 BLOBs."""

from __future__ import annotations

from dataclasses import dataclass

from app.repositories.sqlite import connect_db


@dataclass(frozen=True)
class ChunkInsert:
    id: str
    item_id: str
    position: int
    text: str
    embedding: bytes
    embedding_model: str


@dataclass(frozen=True)
class SearchableChunk:
    id: str
    item_id: str
    title: str
    url: str | None
    source_type: str
    text: str
    embedding: bytes
    embedding_model: str


def list_embedding_models() -> list[str]:
    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT DISTINCT embedding_model
            FROM chunks
            """
        ).fetchall()
    finally:
        connection.close()
    return [str(row["embedding_model"]) for row in rows]


def count_ready_chunks_excluding_model(embedding_model: str) -> int:
    connection = connect_db()
    try:
        row = connection.execute(
            """
            SELECT COUNT(*) AS skipped_count
            FROM chunks
            INNER JOIN items ON items.id = chunks.item_id
            WHERE chunks.embedding_model != ?
              AND items.status = ?
            """,
            (embedding_model, "ready"),
        ).fetchone()
    finally:
        connection.close()
    return int(row["skipped_count"]) if row is not None else 0


def list_ready_chunks_for_model(embedding_model: str) -> list[SearchableChunk]:
    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT
                chunks.id,
                chunks.item_id,
                items.title,
                items.url,
                items.source_type,
                chunks.text,
                chunks.embedding,
                chunks.embedding_model
            FROM chunks
            INNER JOIN items ON items.id = chunks.item_id
            WHERE chunks.embedding_model = ?
              AND items.status = ?
            """,
            (embedding_model, "ready"),
        ).fetchall()
    finally:
        connection.close()

    return [
        SearchableChunk(
            id=row["id"],
            item_id=row["item_id"],
            title=row["title"],
            url=row["url"],
            source_type=row["source_type"],
            text=row["text"],
            embedding=row["embedding"],
            embedding_model=row["embedding_model"],
        )
        for row in rows
    ]


def replace_item_chunks(item_id: str, chunks: list[ChunkInsert]) -> None:
    connection = connect_db()
    try:
        # One transaction keeps GET /items from seeing a half-written chunk set
        # if the process dies mid-insert. The tradeoff is a slightly longer write lock.
        connection.execute("BEGIN")
        connection.execute("DELETE FROM chunks WHERE item_id = ?", (item_id,))
        connection.executemany(
            """
            INSERT INTO chunks (
                id, item_id, position, text, embedding, embedding_model
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk.id,
                    chunk.item_id,
                    chunk.position,
                    chunk.text,
                    chunk.embedding,
                    chunk.embedding_model,
                )
                for chunk in chunks
            ],
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
