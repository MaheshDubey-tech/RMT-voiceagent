"""FastAPI application entrypoint."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin_routes import router as admin_router
from app.api.dependencies import get_container
from app.api.health_routes import router as health_router
from app.api.plivo_routes import router as plivo_router
from app.config import get_settings
from app.security.rate_limiter import SlidingWindowRateLimiter
from app.telephony.plivo_setup import configure_inbound_application

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _warmup_llm_connection(container) -> None:
    """Pre-warm Gemini TLS/HTTP pool in background so the first caller gets ~1s latency."""
    try:
        await container.retriever.warm_catalog()
    except Exception as exc:
        logger.debug("RMT knowledge warmup skipped: %s", exc)
    if container.llm.is_mock:
        return
    try:
        async for _ in container.llm.generate_stream(
            system_prompt="Reply with ok.",
            history=[],
            user_message="ping",
        ):
            pass
        logger.info("Gemini LLM connection pre-warmed.")
    except Exception as exc:
        logger.debug("Gemini pre-warm skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    container = get_container()
    await configure_inbound_application(container.settings)
    kb_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "knowledge-base"))
    if not os.path.isdir(kb_dir):
        kb_dir = "/app/knowledge-base"
    try:
        await container.retriever.seed_sample_knowledge_if_empty(kb_dir)
    except Exception as exc:
        logger.warning("Sample knowledge seeding skipped: %s", exc)
    asyncio.create_task(_warmup_llm_connection(container))
    yield


app = FastAPI(
    title="Rainbow Media Tech AI Voice Agent API",
    version="1.0.0",
    description="Multilingual company reception and sales voice agent for Rainbow Media Tech.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.add_middleware(SlidingWindowRateLimiter, requests_per_minute=settings.rate_limit_per_minute)

app.include_router(health_router)
app.include_router(plivo_router)
app.include_router(admin_router)
