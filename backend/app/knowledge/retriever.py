"""Grounded RMT company retriever combining approved company FAQs, company profile details, and pgvector chunks."""

import asyncio
import hashlib
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.database.repository import DatabaseRepository
from app.knowledge.chunker import chunk_text
from app.knowledge.embeddings import EmbeddingProvider
from app.knowledge.extractors import extract_document_content


@dataclass
class RetrievalResult:
    context_text: str
    sources: List[Dict[str, Any]]
    grounded: bool
    matched_faq_ids: List[str]


_STOPWORDS = {
    "what", "is", "the", "are", "for", "and", "or", "in", "of", "to", "a", "an",
    "can", "you", "tell", "me", "about", "please", "how", "when", "where", "do",
    "does", "kya", "hai", "hain", "ke", "ki", "ka", "aur", "batao", "bataiye",
    "ahe", "kaay", "kiti", "madhe", "sathi",
}


def _lexical_score(query: str, target: str) -> float:
    q_words = {w for w in re.findall(r"\w+", (query or "").lower()) if w not in _STOPWORDS and len(w) > 1}
    if not q_words:
        return 0.0
    t_words = set(re.findall(r"\w+", (target or "").lower()))
    hits = sum(1 for w in q_words if w in t_words)
    return hits / len(q_words)


class KnowledgeRetriever:
    """Indexes clinic knowledge documents and performs low-latency grounded retrieval."""

    def __init__(self, repo: DatabaseRepository, embedder: EmbeddingProvider):
        self.repo = repo
        self.embedder = embedder
        self._catalog_cache = None
        self._catalog_cache_until = 0.0
        self._catalog_lock = asyncio.Lock()

    async def warm_catalog(self) -> None:
        """Load the small RMT FAQ/profile/document index before the first live call."""
        await self._load_catalog()

    async def _load_catalog(self):
        if self._catalog_cache is not None and time.monotonic() < self._catalog_cache_until:
            return self._catalog_cache
        async with self._catalog_lock:
            if self._catalog_cache is not None and time.monotonic() < self._catalog_cache_until:
                return self._catalog_cache
            catalog = await asyncio.gather(
                self.repo.get_active_college(),
                self.repo.list_faqs(active_only=True),
                self.repo.list_knowledge_documents(),
            )
            self._catalog_cache = catalog
            # Keep admin edits fresh while reusing Supabase reads across turns.
            self._catalog_cache_until = time.monotonic() + 20.0
            return catalog

    def invalidate_catalog(self) -> None:
        self._catalog_cache = None
        self._catalog_cache_until = 0.0

    async def index_document(
        self,
        title: str,
        source_type: str,
        college_id: Optional[str] = None,
        category: str = "General",
        language: str = "en-IN",
        file_bytes: bytes = b"",
        url: str = "",
        raw_text: str = "",
        source_uri: Optional[str] = None,
        is_approved: bool = True,
    ) -> Dict[str, Any]:
        """Extract, chunk, embed, and store a knowledge document in the database."""
        clinic = await self.repo.get_active_college()
        target_clinic_id = college_id or clinic["id"]
        clean_text, injection_flagged = await extract_document_content(
            source_type=source_type,
            file_bytes=file_bytes,
            url=url,
            raw_text=raw_text,
        )
        checksum = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
        doc = await self.repo.create_knowledge_document(
            {
                "college_id": target_clinic_id,
                "title": title,
                "source_type": source_type,
                "source_uri": source_uri or url or None,
                "category": category,
                "language": language,
                "raw_content": clean_text,
                "checksum": checksum,
                "status": "processing",
                "is_approved": is_approved,
                "is_active": True,
                "metadata": {"injection_sanitized": injection_flagged},
            }
        )
        return await self.reindex_document(doc["id"])

    async def reindex_document(self, doc_id: str) -> Dict[str, Any]:
        """Re-chunk and re-embed an existing knowledge document."""
        doc = await self.repo.get_knowledge_document(doc_id)
        if not doc:
            raise ValueError(f"Knowledge document {doc_id} not found")

        text = doc.get("raw_content") or ""
        if not text and doc.get("source_type") == "url" and doc.get("source_uri"):
            text, _ = await extract_document_content("url", url=doc["source_uri"])

        chunks = chunk_text(
            text=text,
            category=doc.get("category", "General"),
            language=doc.get("language", "en-IN"),
            metadata={"title": doc.get("title", ""), "source_type": doc.get("source_type", "")},
        )
        if chunks:
            vectors = await self.embedder.embed_batch([c["content"] for c in chunks])
            for ch, vec in zip(chunks, vectors):
                ch["embedding"] = vec
            count = await self.repo.replace_document_chunks(doc_id, doc["college_id"], chunks)
        else:
            count = 0

        updated = await self.repo.update_knowledge_document(
            doc_id,
            {"chunk_count": count, "status": "indexed"},
        )
        self.invalidate_catalog()
        return updated or doc

    async def seed_sample_knowledge_if_empty(self, kb_dir: str) -> None:
        """Index bundled company knowledge when no active documents exist."""
        existing = await self.repo.list_knowledge_documents()
        if any(doc.get("is_active", True) for doc in existing) or not os.path.isdir(kb_dir):
            return
        for fname in sorted(os.listdir(kb_dir)):
            fpath = os.path.join(kb_dir, fname)
            if not os.path.isfile(fpath):
                continue
            ext = os.path.splitext(fname)[1].lower().lstrip(".")
            if ext not in ("md", "txt", "csv", "pdf"):
                continue
            with open(fpath, "rb") as f:
                data = f.read()
            source_type = "markdown" if ext == "md" else ext
            await self.index_document(
                title=f"Rainbow Media Tech: {fname}",
                source_type=source_type,
                category="Company Guide",
                language="en-IN",
                file_bytes=data,
                source_uri=fname,
                is_approved=True,
            )

    async def _vector_search(
        self, query: str, clinic_id: Optional[str], language: Optional[str], top_k: int
    ) -> List[Dict[str, Any]]:
        query_vec = await self.embedder.embed_text(query)
        return await self.repo.search_knowledge_chunks(
            query_embedding=query_vec,
            match_count=top_k,
            min_similarity=0.18 if self.embedder.is_mock else 0.35,
            college_id=clinic_id,
            language=language,
        )

    async def retrieve(
        self,
        query: str,
        language: Optional[str] = None,
        top_k: int = 5,
    ) -> RetrievalResult:
        """Retrieve RMT company information only; never include clinical or patient records."""
        company, faqs, docs_list = await self._load_catalog()
        company_id = company.get("id")
        sources: List[Dict[str, Any]] = []
        matched_faq_ids: List[str] = []

        # Ignore legacy clinic FAQs even if an old database has not run the RMT migration.
        clinical_terms = re.compile(r"\b(doctor|patient|clinic|hospital|diagnos(?:is|e)|prescription|opd)\b", re.I)
        scored_faqs = []
        for faq in faqs:
            blob = f"{faq.get('question')} {faq.get('answer')} {' '.join(faq.get('keywords') or [])} {faq.get('category')}"
            if clinical_terms.search(blob):
                continue
            score = _lexical_score(query, blob)
            if score >= 0.18:
                scored_faqs.append((score, faq))
        scored_faqs.sort(key=lambda item: item[0], reverse=True)
        for score, faq in scored_faqs[:3]:
            matched_faq_ids.append(faq["id"])
            sources.append({
                "type": "company_faq",
                "title": faq["question"],
                "similarity": round(score, 3),
                "content": f"Q: {faq['question']} A: {faq['answer']}",
            })

        contact_query = any(word in (query or "").lower() for word in ("address", "office", "location", "where", "phone", "contact", "visit"))
        if contact_query:
            sources.append({
                "type": "company_profile",
                "title": company.get("name") or "Rainbow Media Tech",
                "similarity": 0.8,
                "content": (
                    f"Rainbow Media Tech office: {company.get('address')}, {company.get('city')}, "
                    f"{company.get('state')} {company.get('pincode')}. "
                    f"Directions: {company.get('directions')}. Phone: {company.get('enquiry_phone')}."
                ),
            })

        has_strong_faq_match = any(
            source.get("type") == "company_faq" and source.get("similarity", 0.0) >= 0.6
            for source in sources
        )
        has_active_documents = any(
            doc.get("is_active", True) and doc.get("is_approved", True) for doc in docs_list
        )
        vector_task = None
        if has_active_documents and not has_strong_faq_match:
            vector_task = asyncio.create_task(self._vector_search(query, company_id, language, top_k))
        chunks: List[Dict[str, Any]] = []
        if vector_task is not None:
            try:
                # Keep retrieval useful when fast, but don't hold a phone reply
                # for multiple seconds on a slow embedding/vector request.
                chunks = await asyncio.wait_for(vector_task, timeout=0.45)
            except Exception:
                vector_task.cancel()
                chunks = []

        for chunk in chunks:
            content = chunk.get("content", "")
            if clinical_terms.search(content):
                continue
            sources.append({
                "type": "company_knowledge",
                "title": (chunk.get("metadata") or {}).get("title", "RMT Service Information"),
                "category": chunk.get("category", "Company Guide"),
                "similarity": round(float(chunk.get("similarity", 0.0)), 3),
                "content": content,
            })

        sources = sources[:6]
        context_lines = [
            f"[SOURCE {i} | {source['type']} | {source['title']}]\n{source['content']}"
            for i, source in enumerate(sources, start=1)
        ]
        return RetrievalResult(
            context_text="\n\n".join(context_lines),
            sources=sources,
            grounded=bool(sources),
            matched_faq_ids=matched_faq_ids,
        )
