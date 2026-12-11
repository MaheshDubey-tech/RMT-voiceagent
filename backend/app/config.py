"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings for the voice agent backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Plivo Telephony
    plivo_auth_id: str = Field(default="", alias="PLIVO_AUTH_ID")
    plivo_auth_token: str = Field(default="", alias="PLIVO_AUTH_TOKEN")
    plivo_phone_number: str = Field(default="", alias="PLIVO_PHONE_NUMBER")

    # Sarvam AI
    sarvam_api_key: str = Field(default="", alias="SARVAM_API_KEY")
    sarvam_stt_model: str = Field(default="saaras:v4", alias="SARVAM_STT_MODEL")
    sarvam_tts_model: str = Field(default="bulbul:v4-flash", alias="SARVAM_TTS_MODEL")
    sarvam_tts_voice: str = Field(default="simran_en_customer", alias="SARVAM_TTS_VOICE")

    # Google Gemini
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.1-flash-lite", alias="GEMINI_MODEL")
    llm_provider: str = Field(default="gemini", alias="LLM_PROVIDER")
    embedding_model: str = Field(default="gemini-embedding-001", alias="EMBEDDING_MODEL")
    embedding_dimensions: int = Field(default=768, alias="EMBEDDING_DIMENSIONS")

    # Supabase
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")

    # Public URLs
    public_backend_url: str = Field(default="http://localhost:8000", alias="PUBLIC_BACKEND_URL")
    public_websocket_url: str = Field(default="ws://localhost:8000", alias="PUBLIC_WEBSOCKET_URL")
    next_public_api_url: str = Field(default="http://localhost:8000", alias="NEXT_PUBLIC_API_URL")

    # Company / Reception Settings (legacy environment names remain accepted)
    college_name: str = Field(
        default="Rainbow Media Tech", alias="COLLEGE_NAME"
    )
    clinic_name: str = Field(
        default="Rainbow Media Tech", alias="CLINIC_NAME"
    )
    college_human_transfer_number: str = Field(
        default="", alias="COLLEGE_HUMAN_TRANSFER_NUMBER"
    )
    enable_plivo_sms_notifications: bool = Field(
        default=False, alias="ENABLE_PLIVO_SMS_NOTIFICATIONS"
    )
    doctor_notify_webhook_url: str = Field(
        default="", alias="DOCTOR_NOTIFY_WEBHOOK_URL"
    )

    @property
    def active_clinic_name(self) -> str:
        return self.clinic_name or self.college_name

    # Security & Privacy
    websocket_signing_secret: str = Field(
        default="dev-insecure-ws-secret-change-in-production",
        alias="WEBSOCKET_SIGNING_SECRET",
    )
    admin_api_secret: str = Field(
        default="dev-insecure-admin-secret-change-in-production",
        alias="ADMIN_API_SECRET",
    )
    max_call_duration_seconds: int = Field(default=600, alias="MAX_CALL_DURATION_SECONDS")
    silence_timeout_seconds: int = Field(default=12, alias="SILENCE_TIMEOUT_SECONDS")
    enable_call_recording: bool = Field(default=False, alias="ENABLE_CALL_RECORDING")
    enable_transcript_storage: bool = Field(default=False, alias="ENABLE_TRANSCRIPT_STORAGE")
    rate_limit_per_minute: int = Field(default=60, alias="RATE_LIMIT_PER_MINUTE")
    allowed_origins: str = Field(default="http://localhost:3000", alias="ALLOWED_ORIGINS")

    # Runtime Mode
    use_mock_providers: bool = Field(default=False, alias="USE_MOCK_PROVIDERS")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @property
    def cors_origins(self) -> List[str]:
        """Parse comma-separated CORS allowed origins."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def has_plivo_credentials(self) -> bool:
        return bool(self.plivo_auth_id and self.plivo_auth_token)

    @property
    def has_sarvam_credentials(self) -> bool:
        return bool(self.sarvam_api_key)

    @property
    def has_gemini_credentials(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def active_llm_model(self) -> str:
        return self.gemini_model

    @property
    def has_supabase_credentials(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def normalized_ws_base_url(self) -> str:
        """Return wss:// or ws:// base URL without trailing slash."""
        if self.public_websocket_url:
            return self.public_websocket_url.rstrip("/")
        base = self.public_backend_url.rstrip("/")
        if base.startswith("https://"):
            return "wss://" + base[len("https://"):]
        if base.startswith("http://"):
            return "ws://" + base[len("http://"):]
        return base


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
