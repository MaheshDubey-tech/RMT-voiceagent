"""Plivo Voice API webhook endpoints and bidirectional WebSocket audio stream."""

import logging
from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, status

from app.api.dependencies import AppContainer, get_container
from app.database.repository import hash_caller
from app.security.plivo_auth import (
    create_ws_token,
    reconstruct_external_url,
    reconstruct_ws_http_url,
    verify_plivo_v3_signature,
    verify_ws_token,
)
from app.security.sanitizer import mask_phone_number, validate_e164_phone
from app.telephony.plivo_xml import (
    build_hangup_speak_xml,
    build_stream_xml,
    build_transfer_dial_xml,
)
from app.voice.pipeline import CallSession

logger = logging.getLogger(__name__)
router = APIRouter(tags=["plivo"])


async def _parse_form_or_json(request: Request) -> Dict[str, str]:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        body = await request.json()
        return {str(k): str(v) for k, v in (body or {}).items()}
    form = await request.form()
    return {str(k): str(v) for k, v in form.items()}


def _verify_plivo_request(
    request: Request,
    params: Dict[str, str],
    container: AppContainer,
) -> None:
    """Enforce Plivo V3 webhook signature validation whenever Plivo Auth Token is active."""
    settings = container.settings
    if not settings.plivo_auth_token:
        return

    signature = request.headers.get("x-plivo-signature-v3", "")
    nonce = request.headers.get("x-plivo-signature-v3-nonce", "")
    if not signature or not nonce:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing Plivo V3 signature headers",
        )

    uri = reconstruct_external_url(request, settings)
    valid = verify_plivo_v3_signature(
        uri=uri,
        method=request.method,
        nonce=nonce,
        signature=signature,
        auth_token=settings.plivo_auth_token,
        params=params,
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Plivo V3 webhook signature",
        )


@router.post("/api/plivo/answer")
async def plivo_answer_webhook(
    request: Request,
    container: AppContainer = Depends(get_container),
):
    """Handle incoming Plivo call webhook and return valid Plivo <Stream> XML."""
    params = await _parse_form_or_json(request)
    _verify_plivo_request(request, params, container)

    call_uuid = params.get("CallUUID") or params.get("ALegUUID") or "unknown"
    from_number = params.get("From") or params.get("CLID") or ""
    to_number = params.get("To") or container.settings.plivo_phone_number or ""

    agent_cfg = await container.repo.get_agent_settings()
    if not agent_cfg.get("is_agent_available", True):
        office_hours = agent_cfg.get("office_hours", "Monday to Saturday, 9:30 AM to 8:30 PM IST")
        xml_body = build_hangup_speak_xml(
            f"Thank you for calling {container.settings.active_clinic_name}. "
            f"Our AI assistant is currently offline. Please contact our team during business hours: {office_hours}."
        )
        return Response(content=xml_body, media_type="application/xml")

    consent_transcript = bool(agent_cfg.get("enable_transcript_storage", False))
    consent_recording = bool(agent_cfg.get("enable_call_recording", False))

    await container.repo.upsert_call(
        {
            "call_uuid": call_uuid,
            "caller_masked": mask_phone_number(from_number),
            "caller_hash": hash_caller(from_number) if from_number else None,
            "to_number": mask_phone_number(to_number) if to_number else None,
            "direction": "inbound",
            "status": "initiated",
            "detected_language": agent_cfg.get("default_language", "en-IN"),
            "consent_transcript_storage": consent_transcript,
            "consent_recording": consent_recording,
            "is_simulated": False,
        }
    )

    ws_token = create_ws_token(
        call_uuid=call_uuid,
        secret=container.settings.websocket_signing_secret,
        ttl_seconds=900,
    )
    ws_url = f"{container.settings.normalized_ws_base_url}/ws/plivo?token={ws_token}&call_uuid={call_uuid}"
    status_cb_url = f"{container.settings.public_backend_url.rstrip('/')}/api/plivo/status"
    max_dur = int(agent_cfg.get("max_call_duration_seconds", container.settings.max_call_duration_seconds))

    xml_body = build_stream_xml(
        ws_url=ws_url,
        status_callback_url=status_cb_url,
        max_duration_seconds=max_dur,
        content_type="audio/x-mulaw;rate=8000",
    )
    return Response(content=xml_body, media_type="application/xml")


@router.post("/api/plivo/hangup")
async def plivo_hangup_webhook(
    request: Request,
    container: AppContainer = Depends(get_container),
):
    """Handle Plivo hangup callback, persisting final call status, duration, and hangup cause."""
    params = await _parse_form_or_json(request)
    _verify_plivo_request(request, params, container)

    call_uuid = params.get("CallUUID") or params.get("ALegUUID") or ""
    if not call_uuid:
        return {"status": "ignored", "reason": "missing CallUUID"}

    duration_raw = params.get("Duration") or params.get("CallDuration") or "0"
    try:
        duration_sec = int(float(duration_raw))
    except ValueError:
        duration_sec = 0

    hangup_cause = params.get("HangupCauseName") or params.get("HangupCause") or "normal_clearing"
    call_status_raw = (params.get("CallStatus") or "").lower()

    existing = await container.repo.get_call_by_uuid(call_uuid)
    if existing and existing.get("status") == "transferred":
        final_status = "transferred"
    elif call_status_raw in ("no-answer", "busy", "cancel"):
        final_status = "missed"
    elif call_status_raw == "failed" or "fail" in hangup_cause.lower():
        final_status = "failed"
    else:
        final_status = "completed"

    await container.repo.upsert_call(
        {
            "call_uuid": call_uuid,
            "status": final_status,
            "duration_seconds": duration_sec,
            "hangup_cause": hangup_cause,
            "ended_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    return {"status": "ok", "call_uuid": call_uuid, "final_status": final_status}


@router.post("/api/plivo/status")
async def plivo_status_webhook(
    request: Request,
    container: AppContainer = Depends(get_container),
):
    """Handle Plivo call/stream status callbacks (ringing, in-progress, stream started/stopped)."""
    params = await _parse_form_or_json(request)
    _verify_plivo_request(request, params, container)

    call_uuid = params.get("CallUUID") or params.get("CallId") or ""
    stream_id = params.get("StreamId") or params.get("streamId")
    event_status = (params.get("Event") or params.get("CallStatus") or "").lower()

    if call_uuid:
        patch: Dict[str, object] = {"call_uuid": call_uuid}
        if stream_id:
            patch["stream_id"] = stream_id
        if event_status in ("in-progress", "answered", "started"):
            patch["status"] = "in_progress"
        elif event_status == "failed":
            patch["status"] = "failed"
        await container.repo.upsert_call(patch)

    return {"status": "received", "call_uuid": call_uuid}


@router.post("/api/plivo/transfer-xml")
async def plivo_transfer_xml(
    request: Request,
    container: AppContainer = Depends(get_container),
):
    """Return Plivo <Dial> XML when transferring an active call to a human representative."""
    params = await _parse_form_or_json(request)
    _verify_plivo_request(request, params, container)

    agent_cfg = await container.repo.get_agent_settings()
    raw_number = (
        agent_cfg.get("human_transfer_number")
        or container.settings.college_human_transfer_number
    )
    if not raw_number:
        xml_body = build_hangup_speak_xml(
            "Sorry, a live transfer to the Rainbow Media Tech team is not configured. I can arrange a callback request instead."
        )
        return Response(content=xml_body, media_type="application/xml")

    try:
        transfer_number = validate_e164_phone(raw_number)
    except ValueError:
        xml_body = build_hangup_speak_xml(
            "Sorry, the Rainbow Media Tech transfer line is unavailable. I can arrange a callback request instead."
        )
        return Response(content=xml_body, media_type="application/xml")

    xml_body = build_transfer_dial_xml(
        transfer_number=transfer_number,
        caller_id=container.settings.plivo_phone_number,
        announcement="Connecting you to the Rainbow Media Tech team now. Please hold.",
        action_url=f"{container.settings.public_backend_url.rstrip('/')}/api/plivo/hangup",
    )
    return Response(content=xml_body, media_type="application/xml")


@router.websocket("/ws/plivo")
async def plivo_audio_websocket(websocket: WebSocket):
    """Secure bidirectional WebSocket endpoint for Plivo audio streaming."""
    container = get_container()
    settings = container.settings

    token = websocket.query_params.get("token", "")
    call_uuid_param = websocket.query_params.get("call_uuid", "unknown")

    # Authenticate via short-lived HMAC token OR Plivo V3 WS handshake signature
    token_payload = verify_ws_token(token, settings.websocket_signing_secret) if token else None

    headers = {
        k.decode("latin-1").lower(): v.decode("latin-1")
        for k, v in websocket.scope.get("headers", [])
    }
    sig_v3 = headers.get("x-plivo-signature-v3", "")
    nonce_v3 = headers.get("x-plivo-signature-v3-nonce", "")
    v3_valid = False
    if settings.plivo_auth_token and sig_v3 and nonce_v3:
        ws_http_uri = reconstruct_ws_http_url(websocket, settings)
        v3_valid = verify_plivo_v3_signature(
            uri=ws_http_uri,
            method="GET",
            nonce=nonce_v3,
            signature=sig_v3,
            auth_token=settings.plivo_auth_token,
        )

    if token_payload is None and not v3_valid:
        logger.warning("Rejected unauthorized WebSocket upgrade for call_uuid=%s", call_uuid_param)
        await websocket.close(code=1008)
        return

    call_uuid = str((token_payload or {}).get("call_uuid") or call_uuid_param)
    await websocket.accept()

    session = CallSession(
        websocket=websocket,
        call_uuid=call_uuid,
        settings=settings,
        repo=container.repo,
        agent=container.agent,
        tts=container.tts,
        plivo_client=container.plivo_client,
    )
    container.session_manager.register(session)
    try:
        await session.run()
    finally:
        container.session_manager.unregister(session.call_uuid)
