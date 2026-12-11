"""Embedding provider using Google GenAI (`gemini-embedding-001`) with LRU cache + deterministic mock."""

import asyncio
import hashlib
import math
import re
from collections import OrderedDict
from functools import lru_cache
from typing import List

from app.config import Settings, get_settings

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None


class EmbeddingProvider:
    """Base embedding provider interface."""

    is_mock: bool = False

    async def embed_text(self, text: str) -> List[float]:
        raise NotImplementedError

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        return [await self.embed_text(t) for t in texts]


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic character/word n-gram hash embedding for offline tests without API calls."""

    is_mock: bool = True

    def __init__(self, dimensions: int = 768):
        self.dimensions = dimensions

    async def embed_text(self, text: str) -> List[float]:
        vec = [0.0] * self.dimensions
        normalized = re.sub(r"[^\w\s]", " ", (text or "").lower())
        tokens = normalized.split()
        features: List[str] = []
        for tok in tokens:
            features.append(tok)
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    features.append(tok[i : i + 3])
        if not features:
            return vec

        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


class GoogleGenAIEmbeddingProvider(EmbeddingProvider):
    """Genuine Google Gemini Embedding provider with in-memory LRU query cache for low latency."""

    is_mock: bool = False

    def __init__(self, settings: Settings):
        if genai is None:
            raise RuntimeError("google-genai package is not installed")
        self.client = genai.Client(api_key=settings.gemini_api_key)
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self._cache: OrderedDict[str, List[float]] = OrderedDict()
        self._cache_max = 512

    async def embed_text(self, text: str) -> List[float]:
        key = " ".join((text or "").lower().split())
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        def _call():
            resp = self.client.models.embed_content(
                model=self.model,
                contents=text,
                config=genai_types.EmbedContentConfig(output_dimensionality=self.dimensions),
            )
            return list(resp.embeddings[0].values)

        vec = await asyncio.to_thread(_call)
        self._cache[key] = vec
        if len(self._cache) > self._cache_max:
            self._cache.popitem(last=False)
        return vec

    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        def _call():
            resp = self.client.models.embed_content(
                model=self.model,
                contents=texts,
                config=genai_types.EmbedContentConfig(output_dimensionality=self.dimensions),
            )
            return [list(e.values) for e in resp.embeddings]

        return await asyncio.to_thread(_call)


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if not settings.use_mock_providers and settings.has_gemini_credentials and genai is not None:
        return GoogleGenAIEmbeddingProvider(settings)
    return MockEmbeddingProvider(dimensions=settings.embedding_dimensions)
