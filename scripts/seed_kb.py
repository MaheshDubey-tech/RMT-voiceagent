#!/usr/bin/env python3
"""CLI helper to index local knowledge-base files into Supabase pgvector."""

import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.api.dependencies import get_container  # noqa: E402


async def main() -> None:
    kb_dir = Path(__file__).resolve().parent.parent / "knowledge-base"
    container = get_container()
    if container.repo.is_mock:
        print("WARNING: Running against in-memory repository (Supabase credentials not configured).")
    await container.retriever.seed_sample_knowledge_if_empty(str(kb_dir))
    docs = await container.repo.list_knowledge_documents()
    print(f"Indexed knowledge documents count: {len(docs)}")
    for d in docs:
        print(f" - {d['title']} ({d['chunk_count']} chunks, status={d['status']})")


if __name__ == "__main__":
    asyncio.run(main())
