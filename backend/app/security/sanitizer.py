"""Input validation, PII masking, SSRF protection, and prompt-injection guards."""

import ipaddress
import re
import socket
from typing import Tuple
from urllib.parse import urlparse

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|system)\s+(prompt|rules|instructions)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?(developer|admin|jailbreak|dan)\s+mode", re.IGNORECASE),
    re.compile(r"(reveal|print|dump|show)\s+(your\s+)?(system\s+prompt|api\s*key|secret|password)", re.IGNORECASE),
    re.compile(r"<\s*\|?\s*(system|im_start|im_end|assistant)\s*\|?\s*>", re.IGNORECASE),
    re.compile(r"override\s+(system|security|access)\s+(instructions|restrictions|policy)", re.IGNORECASE),
]

_AADHAAR_REGEX = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_CARD_REGEX = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
_PIN_PASS_REGEX = re.compile(r"(?i)\b(password|passcode|otp|cvv|pin|mpin)\s*(is|:|=)?\s*[a-zA-Z0-9@#$%!]{3,16}")
_E164_REGEX = re.compile(r"^\+?[1-9]\d{6,14}$")


def mask_phone_number(phone: str) -> str:
    """Mask phone number preserving country prefix and last 4 digits (e.g., +91******3210)."""
    cleaned = re.sub(r"[^\d+]", "", phone or "")
    if not cleaned:
        return "unknown"
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    prefix = cleaned[:3] if cleaned.startswith("+") and len(cleaned) > 7 else ""
    last4 = cleaned[-4:]
    masked_len = max(4, len(cleaned) - len(prefix) - 4)
    return f"{prefix}{'*' * masked_len}{last4}"


def mask_sensitive_text(text: str) -> str:
    """Redact potential Aadhaar numbers, payment cards, and passwords/OTPs from logs or transcripts."""
    if not text:
        return ""
    masked = _AADHAAR_REGEX.sub("[REDACTED_ID]", text)
    masked = _CARD_REGEX.sub("[REDACTED_CARD]", masked)
    masked = _PIN_PASS_REGEX.sub(r"\1 [REDACTED_SECRET]", masked)
    return masked


def detect_prompt_injection(text: str) -> bool:
    """Return True if text contains common prompt injection patterns."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str, max_length: int = 4000) -> Tuple[str, bool]:
    """Sanitize untrusted caller or document text and report if injection was detected."""
    if not text:
        return "", False
    trimmed = text.strip()[:max_length]
    flagged = detect_prompt_injection(trimmed)
    cleaned = trimmed
    if flagged:
        for pattern in _INJECTION_PATTERNS:
            cleaned = pattern.sub("[filtered-instruction]", cleaned)
    return cleaned, flagged


def validate_e164_phone(phone: str) -> str:
    """Validate and normalize an E.164 phone number."""
    cleaned = re.sub(r"[\s\-()]", "", (phone or "").strip())
    if not _E164_REGEX.match(cleaned):
        raise ValueError("Invalid phone number format; expected E.164 (e.g., +919876543210)")
    return cleaned if cleaned.startswith("+") else f"+{cleaned}"


def validate_external_url(url: str) -> str:
    """Validate URL for safe server-side fetching (prevents SSRF against private/loopback networks)."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs are allowed")
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("URL must contain a valid hostname")
    if hostname.lower() in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        raise ValueError("Localhost URLs are not permitted")

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            raise ValueError("Private or reserved IP addresses are not permitted")
    except ValueError as exc:
        if "not permitted" in str(exc):
            raise
        # Hostname is a domain name; attempt DNS resolution when online
        try:
            resolved = socket.gethostbyname(hostname)
            ip_obj = ipaddress.ip_address(resolved)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                raise ValueError("Target domain resolves to a private/internal network address")
        except socket.gaierror:
            pass

    return parsed.geturl()
