"""Health and readiness check endpoints."""

from fastapi import APIRouter, Depends

from app.api.dependencies import AppContainer, get_container

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(container: AppContainer = Depends(get_container)):
    """Return application readiness, active call count, and live/mock integration flags."""
    if container.llm.is_mock:
        llm_status = "mock"
    else:
        llm_status = container.settings.llm_provider
    return {
        "status": "ok",
        "environment": container.settings.environment,
        "active_calls": container.session_manager.active_count,
        "providers": {
            "plivo": "live" if container.plivo_client.is_live else "mock",
            "sarvam_tts": "mock" if container.tts.is_mock else "live",
            "sarvam_stt": "live" if (not container.settings.use_mock_providers and container.settings.has_sarvam_credentials) else "mock",
            "llm": llm_status,
            "embeddings": "mock" if container.embedder.is_mock else "live",
            "database": "mock_memory" if container.repo.is_mock else "supabase_pgvector",
        },
        "models": {
            "stt": container.settings.sarvam_stt_model,
            "tts": container.settings.sarvam_tts_model,
            "tts_voice": container.settings.sarvam_tts_voice,
            "llm": container.settings.active_llm_model,
            "embedding": container.settings.embedding_model,
        },
    }
