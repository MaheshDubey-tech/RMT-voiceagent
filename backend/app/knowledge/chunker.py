"""Semantic text chunking with overlap and metadata preservation."""

from typing import Any, Dict, List


def chunk_text(
    text: str,
    chunk_size: int = 800,
    overlap: int = 120,
    category: str = "General",
    language: str = "en-IN",
    metadata: Dict[str, Any] = None,
) -> List[Dict[str, Any]]:
    """Split extracted text into overlapping chunks suitable for embedding and retrieval."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []

    base_meta = dict(metadata or {})
    chunks: List[Dict[str, Any]] = []
    start = 0
    idx = 0
    step = max(100, chunk_size - overlap)

    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            # Prefer breaking on sentence or word boundary
            boundary = max(
                cleaned.rfind(". ", start + step // 2, end),
                cleaned.rfind("? ", start + step // 2, end),
                cleaned.rfind("\n", start + step // 2, end),
            )
            if boundary > start:
                end = boundary + 1
            else:
                space = cleaned.rfind(" ", start + step // 2, end)
                if space > start:
                    end = space

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(
                {
                    "chunk_index": idx,
                    "content": piece,
                    "token_estimate": max(1, len(piece.split())),
                    "category": category,
                    "language": language,
                    "metadata": base_meta,
                }
            )
            idx += 1

        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)

    return chunks
