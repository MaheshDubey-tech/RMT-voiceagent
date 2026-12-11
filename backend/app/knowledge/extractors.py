"""Document text extractors for PDF, CSV, TXT/MD, and college website URLs."""

import csv
import io
from typing import Tuple

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

from app.security.sanitizer import sanitize_untrusted_text, validate_external_url


def extract_pdf_text(file_bytes: bytes) -> str:
    """Extract text page-by-page from a PDF prospectus or brochure."""
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"[Page {idx}]\n{text}")
    return "\n\n".join(pages)


def extract_csv_text(file_bytes: bytes) -> str:
    """Convert CSV rows (e.g., courses, fees, cutoffs) into readable structured text blocks."""
    decoded = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(decoded))
    rows = []
    for idx, row in enumerate(reader, start=1):
        pairs = [f"{k.strip()}: {str(v).strip()}" for k, v in row.items() if k and v is not None and str(v).strip()]
        if pairs:
            rows.append(f"Record {idx}: " + "; ".join(pairs))
    return "\n".join(rows)


def extract_plain_text(file_bytes: bytes) -> str:
    """Decode plain text or markdown documents."""
    return file_bytes.decode("utf-8-sig", errors="replace").strip()


async def extract_url_text(url: str) -> Tuple[str, str]:
    """Fetch and extract readable text from an external college webpage URL (SSRF-safe)."""
    safe_url = validate_external_url(url)
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        response = await client.get(
            safe_url,
            headers={"User-Agent": "CollegeVoiceAgent-Indexer/1.0"},
        )
        response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer"]):
        tag.decompose()
    title = (soup.title.string.strip() if soup.title and soup.title.string else safe_url)
    lines = [line.strip() for line in soup.get_text(separator="\n").splitlines() if line.strip()]
    return title, "\n".join(lines)


async def extract_document_content(
    source_type: str,
    file_bytes: bytes = b"",
    url: str = "",
    raw_text: str = "",
) -> Tuple[str, bool]:
    """Extract and sanitize untrusted document text; returns (clean_text, injection_flagged)."""
    st = source_type.lower()
    if st == "pdf":
        text = extract_pdf_text(file_bytes)
    elif st == "csv":
        text = extract_csv_text(file_bytes)
    elif st in ("txt", "markdown", "md"):
        text = extract_plain_text(file_bytes) if file_bytes else raw_text
    elif st == "url":
        _, text = await extract_url_text(url)
    elif st == "manual":
        text = raw_text
    else:
        raise ValueError(f"Unsupported document source_type: {source_type}")

    cleaned, flagged = sanitize_untrusted_text(text, max_length=250_000)
    return cleaned, flagged
