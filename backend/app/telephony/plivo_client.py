"""Plivo REST API client wrapper for call transfers and live call control."""

import asyncio
import logging
from typing import Any, Dict, Optional

from app.config import Settings

logger = logging.getLogger(__name__)

try:
    import plivo
except ImportError:  # pragma: no cover
    plivo = None


class PlivoTelephonyClient:
    """Wrapper over Plivo RestClient supporting genuine API calls and safe mock mode."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = None
        if not settings.use_mock_providers and settings.has_plivo_credentials and plivo is not None:
            self._client = plivo.RestClient(settings.plivo_auth_id, settings.plivo_auth_token)

    @property
    def is_live(self) -> bool:
        return self._client is not None

    async def transfer_call(self, call_uuid: str, aleg_url: str) -> Dict[str, Any]:
        """Transfer an active call leg to the <Dial> XML URL using Plivo Call Update API."""
        if not self.is_live:
            logger.info("Mock Plivo transfer_call triggered for call_uuid=%s -> %s", call_uuid, aleg_url)
            return {"status": "mock_transferred", "call_uuid": call_uuid, "aleg_url": aleg_url}

        def _do_transfer():
            return self._client.calls.update(
                call_uuid=call_uuid,
                legs="aleg",
                aleg_url=aleg_url,
                aleg_method="POST",
            )

        resp = await asyncio.to_thread(_do_transfer)
        return {"status": "transferred", "response": str(resp)}

    async def hangup_call(self, call_uuid: str) -> Dict[str, Any]:
        """Terminate an active call via Plivo REST API."""
        if not self.is_live:
            logger.info("Mock Plivo hangup_call triggered for call_uuid=%s", call_uuid)
            return {"status": "mock_hangup", "call_uuid": call_uuid}

        def _do_hangup():
            return self._client.calls.delete(call_uuid=call_uuid)

        resp = await asyncio.to_thread(_do_hangup)
        return {"status": "hung_up", "response": str(resp)}
