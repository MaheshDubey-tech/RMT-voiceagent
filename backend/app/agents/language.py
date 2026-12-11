"""Extensible Indian language detection, code-mix support, and spoken pronunciation normalization."""

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class LanguageConfig:
    code: str
    name: str
    native_name: str
    clarification_prompt: str
    fallback_unavailable: str
    default_speaker: str


# Extensible registry: additional Indian languages (e.g. ta-IN, te-IN, gu-IN, bn-IN, kn-IN)
# can be added here without changing pipeline logic.
SUPPORTED_LANGUAGES: Dict[str, LanguageConfig] = {
    "en-IN": LanguageConfig(
        code="en-IN",
        name="English",
        native_name="English",
        clarification_prompt="Could you please let me know if you prefer to continue in English, Hindi, or Marathi?",
        fallback_unavailable=(
            "I do not have verified details on that right now. "
            "Would you like me to arrange a callback from the Rainbow Media Tech team?"
        ),
        default_speaker="simran_en_customer",
    ),
    "hi-IN": LanguageConfig(
        code="hi-IN",
        name="Hindi",
        native_name="हिन्दी",
        clarification_prompt="क्या आप अंग्रेज़ी, हिन्दी या मराठी में बात करना पसंद करेंगे?",
        fallback_unavailable=(
            "मेरे पास अभी इस विषय की सत्यापित जानकारी उपलब्ध नहीं है। "
            "क्या मैं Rainbow Media Tech की टीम से कॉलबैक की व्यवस्था करूँ?"
        ),
        default_speaker="simran_en_customer",
    ),
    "mr-IN": LanguageConfig(
        code="mr-IN",
        name="Marathi",
        native_name="मराठी",
        clarification_prompt="तुम्हाला इंग्रजी, हिंदी की मराठीमध्ये बोलायला आवडेल?",
        fallback_unavailable=(
            "सध्या माझ्याकडे याबद्दलची खात्रीशीर माहिती उपलब्ध नाही. "
            "मी Rainbow Media Tech टीमकडून कॉलबॅकची विनंती करू का?"
        ),
        default_speaker="simran_en_customer",
    ),
}

_MARATHI_MARKERS = {
    "आहे", "आहेत", "नाही", "का", "काय", "कधी", "कुठे", "कसे", "किती", "साठी",
    "मध्ये", "बद्दल", "माहिती", "प्रवेश", "फी", "तुम्ही", "मला", "आम्ही", "माझ्या",
    "ahe", "aahe", "kaay", "kiti", "madhe", "sathi", "mahiti", "kothe", "kuthe", "mala",
    "bolayche", "marathi",
}
_HINDI_MARKERS = {
    "है", "हैं", "नहीं", "क्या", "कब", "कहाँ", "कैसे", "कितनी", "कितना", "के", "लिए",
    "में", "बारे", "जानकारी", "प्रवेश", "फीस", "आप", "मुझे", "हम", "बताइए", "बताओ",
    "hai", "hain", "nahi", "kya", "kab", "kahan", "kaise", "kitni", "kitna", "batao",
    "bataiye", "chahiye", "karna", "karni", "hindi", "mein", "bata",
}
_ENGLISH_MARKERS = {
    "what", "when", "where", "how", "fees", "fee", "marketing", "business", "services",
    "service", "website", "advertising", "branding", "leads", "automation", "please",
    "hello", "hi", "thank", "thanks", "english", "speak",
}

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_MARKDOWN_RE = re.compile(r"[*_`~#>\[\]]")
_BULLET_LINE_RE = re.compile(r"(?m)^\s*[-•*]\s+")
_EMOJI_RE = re.compile(
    "["
    "\U0001F600-\U0001F64F"
    "\U0001F300-\U0001F5FF"
    "\U0001F680-\U0001F6FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002700-\U000027BF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "]+",
    flags=re.UNICODE,
)


def detect_explicit_language_switch(text: str) -> Optional[str]:
    """Detect if the caller explicitly asked to switch to English, Hindi, or Marathi."""
    lower = (text or "").lower()
    if any(p in lower for p in ("in marathi", "marathi mein", "marathi madhe", "मराठीत", "मराठी मध्ये", "speak marathi")):
        return "mr-IN"
    if any(p in lower for p in ("in hindi", "hindi mein", "hindi me", "हिंदी में", "हिन्दी में", "speak hindi")):
        return "hi-IN"
    if any(p in lower for p in ("in english", "english mein", "english madhe", "speak english", "इंग्रजी", "अंग्रेज़ी")):
        return "en-IN"
    return None


def detect_caller_language(
    text: str,
    stt_language_code: Optional[str] = None,
    current_language: str = "en-IN",
) -> Tuple[str, bool]:
    """
    Identify the caller's preferred language.
    Returns (language_code, is_confident). When uncertain, is_confident is False.
    """
    explicit = detect_explicit_language_switch(text)
    if explicit and explicit in SUPPORTED_LANGUAGES:
        return explicit, True

    tokens = set(re.findall(r"[\w\u0900-\u097F]+", (text or "").lower()))
    mr_hits = len(tokens & _MARATHI_MARKERS)
    hi_hits = len(tokens & _HINDI_MARKERS)
    en_hits = len(tokens & _ENGLISH_MARKERS)

    # Strong Marathi lexical signal (handles both Devanagari and Romanized Marathi-English code-mix)
    if mr_hits > hi_hits and mr_hits >= 1:
        return "mr-IN", True
    # Strong Hindi lexical signal (handles both Devanagari and Hinglish code-mix)
    if hi_hits > mr_hits and hi_hits >= 1:
        return "hi-IN", True

    # Trust Sarvam STT language code if it maps to a supported language
    if stt_language_code and stt_language_code in SUPPORTED_LANGUAGES:
        # If Devanagari text arrived and STT reported hi-IN or mr-IN, trust it
        if _DEVANAGARI_RE.search(text or ""):
            return stt_language_code, True
        if stt_language_code == "en-IN" and en_hits >= 1:
            return "en-IN", True
        if len(tokens) >= 3:
            return stt_language_code, True

    if en_hits >= 1 and not _DEVANAGARI_RE.search(text or ""):
        return "en-IN", True

    # Multi-word ASCII sentence with no Devanagari or Hindi/Marathi markers defaults to English
    ascii_words = re.findall(r"\b[a-zA-Z]{2,}\b", text or "")
    if len(ascii_words) >= 3 and not _DEVANAGARI_RE.search(text or "") and mr_hits == 0 and hi_hits == 0:
        return "en-IN", True

    # Short ambiguous utterance (e.g., "hello", "haan", single word)
    if len(tokens) <= 1:
        return current_language, False

    return current_language, False


def clean_spoken_response(text: str) -> str:
    """
    Normalize LLM text for clear voice synthesis:
    - Strip markdown, bullets, and emojis
    - Format currency and course abbreviations for clear pronunciation
    """
    if not text:
        return ""
    cleaned = _EMOJI_RE.sub("", text)
    cleaned = _BULLET_LINE_RE.sub("", cleaned)
    cleaned = _MARKDOWN_RE.sub("", cleaned)

    # Format ₹ or INR amounts clearly for spoken voice without doubling 'rupees'
    cleaned = re.sub(
        r"₹\s*([\d,]+)(?:\s*(?:INR|rupees))?(?=\s|[.,;:!?]|$)",
        r"\1 rupees",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"(?:between\s+)?15,000(?:\s*rupees?)?\s*(?:to|and|through|-|–)\s*25,000,?\s*(?:rupees?)?",
        "15,000 to 25,000 rupees",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\bINR\b", "rupees", cleaned)
    cleaned = re.sub(r"\bB\.?\s*Tech\b", "B Tech", cleaned)
    cleaned = re.sub(r"\bM\.?\s*Tech\b", "M Tech", cleaned)
    cleaned = re.sub(r"\bUG\b", "undergraduate", cleaned)
    cleaned = re.sub(r"\bPG\b", "postgraduate", cleaned)
    cleaned = re.sub(r"\bLPA\b", "lakhs per annum", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
