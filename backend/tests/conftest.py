"""Pytest fixtures configuring isolated mock providers so tests never spend paid API credits."""

import os
import sys
from pathlib import Path

import pytest

# Ensure backend/ is importable and mock mode is active BEFORE importing app modules
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ["USE_MOCK_PROVIDERS"] = "true"
os.environ["PLIVO_AUTH_ID"] = "test-plivo-id"
os.environ["PLIVO_AUTH_TOKEN"] = "test-plivo-secret-token"
os.environ["PLIVO_PHONE_NUMBER"] = "+912055550100"
os.environ["COLLEGE_HUMAN_TRANSFER_NUMBER"] = "+919822000111"
os.environ["WEBSOCKET_SIGNING_SECRET"] = "test-ws-signing-secret"
os.environ["ADMIN_API_SECRET"] = "test-admin-secret"
os.environ["PUBLIC_BACKEND_URL"] = "https://voice.example.ngrok-free.app"
os.environ["PUBLIC_WEBSOCKET_URL"] = "wss://voice.example.ngrok-free.app"
os.environ["ENABLE_TRANSCRIPT_STORAGE"] = "false"
os.environ["ENABLE_CALL_RECORDING"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.api.dependencies import get_container  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database.repository import get_repository  # noqa: E402
from app.knowledge.embeddings import get_embedding_provider  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset cached singletons between test modules when needed."""
    get_settings.cache_clear()
    get_repository.cache_clear()
    get_embedding_provider.cache_clear()
    get_container.cache_clear()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def admin_headers():
    return {"X-Admin-Secret": "test-admin-secret"}
