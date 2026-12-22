"""Split document text into overlapping character chunks."""

from __future__ import annotations

# Recursive splitting beats the alternatives for this app:
# - Fixed-size windows cut through sentences and weaken retrieval.
# - Sentence-only chunking fails on notes without punctuation and on any
#   sentence longer than CHUNK_SIZE.
# - Semantic chunking needs extra embedding calls per document, which is
#   slower and more failure-prone for a local single-user inbox.
# Recursing paragraph -> line -> sentence -> word keeps natural boundaries
# when they exist, then falls back so oversized text still splits.
# The tradeoff is that chunk lengths vary instead of being uniform.

_SEPARATORS = ("\n\n", "\n", ". ", "? ", "! ", "; ", " ")


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    normalised = text.strip()
    if not normalised:
        return []

    pieces = _split_to_fit(normalised, chunk_size, _SEPARATORS)
    return _merge_with_overlap(pieces, chunk_size, chunk_overlap)


def _split_to_fit(text: str, chunk_size: int, separators: tuple[str, ...]) -> list[str]:
    if len(text) <= chunk_size:
        return [text]
    if not separators:
        return _hard_split(text, chunk_size)

    separator = separators[0]
    remaining = separators[1:]
    if separator not in text:
        return _split_to_fit(text, chunk_size, remaining)

    raw_parts = text.split(separator)
    pieces: list[str] = []
    last_index = len(raw_parts) - 1
    for index, part in enumerate(raw_parts):
        piece = part + separator if index < last_index else part
        if not piece:
            continue
        if len(piece) <= chunk_size:
            pieces.append(piece)
        else:
            pieces.extend(_split_to_fit(piece, chunk_size, remaining))
    return pieces


def _hard_split(text: str, chunk_size: int) -> list[str]:
    return [text[index : index + chunk_size] for index in range(0, len(text), chunk_size)]


def _merge_with_overlap(
    pieces: list[str], chunk_size: int, chunk_overlap: int
) -> list[str]:
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = current + piece
        if current and len(candidate) > chunk_size:
            chunks.append(current)
            overlap = current[-chunk_overlap:] if chunk_overlap else ""
            current = overlap + piece
            if len(current) > chunk_size:
                # Overlap plus the next piece can exceed CHUNK_SIZE. Keep the
                # next piece intact rather than emitting an oversized chunk.
                current = piece
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks
