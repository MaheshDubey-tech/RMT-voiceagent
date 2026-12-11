"""Ensure the configured Plivo number routes to the hosted RMT voice agent."""

import logging
import re
from urllib.parse import quote

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

_APPLICATION_NAME = "RainbowMediaTechVoiceAgent"


async def configure_inbound_application(settings: Settings) -> bool:
    """Create/update the RMT Plivo application and assign the configured number.

    Credentials remain in the service environment and are sent only to Plivo's API.
    The operation is idempotent so normal service restarts do not create new apps.
    """
    if settings.use_mock_providers or not settings.has_plivo_credentials or not settings.plivo_phone_number:
        logger.info("Skipping Plivo application setup; credentials or phone number are missing.")
        return False

    phone_digits = re.sub(r"\D", "", settings.plivo_phone_number)
    if not phone_digits:
        logger.warning("Skipping Plivo application setup; configured phone number is invalid.")
        return False

    base_url = settings.public_backend_url.rstrip("/")
    payload = {
        "app_name": _APPLICATION_NAME,
        "answer_url": f"{base_url}/api/plivo/answer",
        "answer_method": "POST",
        "hangup_url": f"{base_url}/api/plivo/hangup",
        "hangup_method": "POST",
    }
    account_url = f"https://api.plivo.com/v1/Account/{quote(settings.plivo_auth_id, safe='')}/"
    number_path = f"Number/{quote(phone_digits, safe='')}/"

    stage = "listing applications"
    try:
        async with httpx.AsyncClient(
            base_url=account_url,
            auth=(settings.plivo_auth_id, settings.plivo_auth_token),
            timeout=httpx.Timeout(12.0),
        ) as client:
            listing = await client.get("Application/", params={"limit": 20})
            listing.raise_for_status()
            objects = listing.json().get("objects", [])
            app = next(
                (item for item in objects if item.get("app_name") == _APPLICATION_NAME),
                None,
            )

            if app:
                app_id = str(app["app_id"])
                stage = "updating application"
                updated = await client.post(
                    f"Application/{quote(app_id, safe='')}/",
                    json={key: value for key, value in payload.items() if key != "app_name"},
                )
                updated.raise_for_status()
            else:
                stage = "creating application"
                created = await client.post("Application/", json=payload)
                created.raise_for_status()
                app_id = str(created.json().get("app_id", ""))
                if not app_id:
                    logger.error("Plivo did not return an application ID during setup.")
                    return False

            stage = "checking configured phone number"
            number = await client.get(number_path)
            number.raise_for_status()
            linked_app = str(number.json().get("application", ""))
            if not re.search(rf"/Application/{re.escape(app_id)}/?$", linked_app):
                stage = "assigning application to phone number"
                assigned = await client.post(number_path, json={"app_id": app_id})
                assigned.raise_for_status()

        logger.info("Plivo inbound application is configured for the RMT voice agent.")
        return True
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        # Log stage and status only; never log request bodies or credentials.
        status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else "n/a"
        logger.error(
            "Plivo inbound application setup failed at %s (HTTP %s; %s).",
            stage,
            status_code,
            type(exc).__name__,
        )
        return False
