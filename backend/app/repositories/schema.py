"""Create the items and chunks tables if they do not already exist."""

from app.repositories.sqlite import connect_db

_ITEMS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK (source_type IN ('note', 'url')),
    title TEXT NOT NULL,
    url TEXT,
    raw_content TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
    error TEXT,
    created_at TEXT NOT NULL
)
"""

_CHUNKS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL,
    embedding_model TEXT NOT NULL,
    FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
)
"""

# Speeds the chunk_count join on GET /items and later per-item chunk reads.
_CHUNKS_ITEM_ID_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_chunks_item_id ON chunks(item_id)
"""


def initialize_schema() -> None:
    connection = connect_db()
    try:
        connection.execute(_ITEMS_TABLE_SQL)
        connection.execute(_CHUNKS_TABLE_SQL)
        connection.execute(_CHUNKS_ITEM_ID_INDEX_SQL)
        connection.commit()
    finally:
        connection.close()
