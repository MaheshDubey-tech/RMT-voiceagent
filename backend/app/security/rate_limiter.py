"""Sliding-window rate limiter middleware for FastAPI."""

import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class SlidingWindowRateLimiter(BaseHTTPMiddleware):
    """In-memory per-IP sliding-window rate limiter protecting API routes."""

    def __init__(self, app, requests_per_minute: int = 60):
        super().__init__(app)
        self.requests_per_minute = max(10, requests_per_minute)
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next) -> Response:
        # Exempt health checks and active Plivo WebSocket upgrades from HTTP throttling
        if request.url.path in ("/health", "/docs", "/openapi.json"):
            return await call_next(request)

        forwarded_for = request.headers.get("x-forwarded-for", "")
        client_ip = forwarded_for.split(",")[0].strip() if forwarded_for else (
            request.client.host if request.client else "unknown"
        )
        now = time.monotonic()
        window_start = now - 60.0
        bucket = self._buckets[client_ip]

        while bucket and bucket[0] < window_start:
            bucket.popleft()

        if len(bucket) >= self.requests_per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please try again shortly."},
            )

        bucket.append(now)
        return await call_next(request)
