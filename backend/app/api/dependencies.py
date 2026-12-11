"""Shared dependency container for FastAPI routes and WebSocket handlers."""

from functools import lru_cache

from app.agents.college_agent import CollegeEnquiryAgent
from app.config import Settings, get_settings
from app.database.repository import DatabaseRepository, get_repository
from app.knowledge.embeddings import EmbeddingProvider, get_embedding_provider
from app.knowledge.retriever import KnowledgeRetriever
from app.services.gemini_llm import BaseLLMService, create_llm_service
from app.services.notification_service import DoctorNotificationService
from app.services.sarvam_tts import BaseTTSService, create_tts_service
from app.telephony.plivo_client import PlivoTelephonyClient
from app.voice.pipeline import CallSessionManager


class AppContainer:
    """Holds singleton service instances initialized once per process."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.repo: DatabaseRepository = get_repository()
        self.embedder: EmbeddingProvider = get_embedding_provider()
        self.retriever = KnowledgeRetriever(repo=self.repo, embedder=self.embedder)
        self.llm: BaseLLMService = create_llm_service(settings)
        self.tts: BaseTTSService = create_tts_service(settings)
        self.plivo_client = PlivoTelephonyClient(settings)
        self.notifier = DoctorNotificationService(settings=settings, repo=self.repo)
        self.agent = CollegeEnquiryAgent(
            repo=self.repo,
            retriever=self.retriever,
            llm=self.llm,
        )
        self.session_manager = CallSessionManager()


@lru_cache(maxsize=1)
def get_container() -> AppContainer:
    return AppContainer(get_settings())
