"""Plivo webhook signature validation (V3) and short-lived WebSocket token auth."""

import base64
import hashlib
import hmac
import json
import time
from typing import Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import Request, WebSocket

from app.config import Settings

try:
    import plivo.utils as plivo_utils
except ImportError:  # pragma: no cover - fallback when plivo SDK is unavailable
    plivo_utils = None


def _compute_v3_signature(
    uri: str,
    method: str,
    nonce: str,
    auth_token: str,
    params: Optional[Dict[str, str]] = None,
) -> str:
    """Compute Plivo V3 HMAC-SHA256 signature matching Plivo's official algorithm."""
    parsed = urlparse(uri)
    base_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))

    combined_params: Dict[str, str] = {}
    if parsed.query:
        for k, v in parse_qsl(parsed.query, keep_blank_values=True):
            combined_params[k] = v

    if method.upper() == "POST" and params:
        for k, v in params.items():
            combined_params[str(k)] = str(v)

    sorted_items = sorted(combined_params.items(), key=lambda kv: kv[0])
    if sorted_items:
        # Plivo appends sorted key+value pairs concatenated without '=' or '&' for POST,
        # or query string for GET; plivo SDK is authoritative when installed.
        param_str = "".join(f"{k}{v}" for k, v in sorted_items)
        payload = f"{base_url}?{urlencode(sorted_items)}{nonce}" if method.upper() == "GET" else f"{base_url}{param_str}.{nonce}"
    else:
        payload = f"{base_url}.{nonce}"

    digest = hmac.new(
        auth_token.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def reconstruct_external_url(request: Request, settings: Settings) -> str:
    """Reconstruct the exact external HTTPS URL Plivo called (proxy-safe for ngrok/Railway/Render)."""
    forwarded_proto = request.headers.get("x-forwarded-proto")
    forwarded_host = request.headers.get("x-forwarded-host")
    if forwarded_proto and forwarded_host:
        scheme = forwarded_proto.split(",")[0].strip()
        host = forwarded_host.split(",")[0].strip()
        path = request.url.path
        query = request.url.query
        return f"{scheme}://{host}{path}" + (f"?{query}" if query else "")

    if settings.public_backend_url and "localhost" not in settings.public_backend_url:
        base = settings.public_backend_url.rstrip("/")
        path = request.url.path
        query = request.url.query
        return f"{base}{path}" + (f"?{query}" if query else "")

    return str(request.url)


def reconstruct_ws_http_url(websocket: WebSocket, settings: Settings) -> str:
    """Reconstruct the HTTP/HTTPS URI corresponding to a WebSocket handshake."""
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in websocket.scope.get("headers", [])}
    proto = headers.get("x-forwarded-proto")
    host = headers.get("x-forwarded-host") or headers.get("host", "localhost")
    if not proto:
        scheme = websocket.scope.get("scheme", "wss")
        proto = "https" if scheme in ("wss", "https") else "http"
    path = websocket.scope.get("path", "/ws/plivo")
    query_bytes = websocket.scope.get("query_string", b"")
    query = query_bytes.decode("latin-1") if query_bytes else ""
    return f"{proto}://{host}{path}" + (f"?{query}" if query else "")


def verify_plivo_v3_signature(
    uri: str,
    method: str,
    nonce: str,
    signature: str,
    auth_token: str,
    params: Optional[Dict[str, str]] = None,
) -> bool:
    """Validate Plivo X-Plivo-Signature-V3 using official Plivo SDK with safe fallback."""
    if not nonce or not signature or not auth_token:
        return False

    if plivo_utils is not None and hasattr(plivo_utils, "validate_v3_signature"):
        try:
            if method.upper() == "GET":
                return bool(
                    plivo_utils.validate_v3_signature(
                        uri=uri,
                        method="GET",
                        nonce=nonce,
                        auth_token=auth_token,
                        v3_signature=signature,
                    )
                )
            return bool(
                plivo_utils.validate_v3_signature(
                    uri=uri,
                    method=method.upper(),
                    nonce=nonce,
                    auth_token=auth_token,
                    v3_signature=signature,
                    params=params or {},
                )
            )
        except Exception:
            return False

    expected = _compute_v3_signature(uri=uri, method=method, nonce=nonce, auth_token=auth_token, params=params)
    return hmac.compare_digest(expected, signature)


def create_ws_token(call_uuid: str, secret: str, ttl_seconds: int = 900) -> str:
    """Create a short-lived HMAC-SHA256 signed WebSocket authorization token."""
    payload = {
        "call_uuid": call_uuid,
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{b64_payload}.{b64_sig}"


def verify_ws_token(token: str, secret: str) -> Optional[Dict[str, object]]:
    """Verify a short-lived signed WebSocket token and return payload if valid."""
    if not token or "." not in token or not secret:
        return None
    try:
        b64_payload, b64_sig = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"),
            b64_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
        if not hmac.compare_digest(expected_b64, b64_sig):
            return None

        padded = b64_payload + "=" * ((4 - len(b64_payload) % 4) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None
