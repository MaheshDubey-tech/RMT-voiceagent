"""Tests for Plivo webhooks, XML generation, V3 signature validation, and call transfer."""

import base64
import hashlib
import hmac
import xml.etree.ElementTree as ET

import plivo.utils

from app.security.plivo_auth import create_ws_token, verify_plivo_v3_signature, verify_ws_token
from app.telephony.plivo_xml import build_hangup_speak_xml, build_stream_xml, build_transfer_dial_xml


def _sign_v3_with_sdk(uri: str, method: str, nonce: str, auth_token: str, params: dict) -> str:
    """Generate a valid Plivo V3 signature using Plivo's official signature_v3 helper."""
    from plivo.utils.signature_v3 import construct_get_url, construct_post_url, get_signature_v3

    base_url = (
        construct_get_url(uri, dict(params)).decode("utf-8")
        if method.upper() == "GET"
        else construct_post_url(uri, dict(params)).decode("utf-8")
    )
    sig = get_signature_v3(auth_token, base_url, nonce)
    return sig.decode("utf-8") if isinstance(sig, bytes) else str(sig)


def test_plivo_xml_generation():
    stream_xml = build_stream_xml(
        ws_url="wss://voice.example.ngrok-free.app/ws/plivo?token=abc&call_uuid=123",
        status_callback_url="https://voice.example.ngrok-free.app/api/plivo/status",
        max_duration_seconds=600,
    )
    root = ET.fromstring(stream_xml)
    stream_el = root.find("Stream")
    assert stream_el is not None
    assert stream_el.attrib["bidirectional"] == "true"
    assert stream_el.attrib["keepCallAlive"] == "true"
    assert stream_el.attrib["contentType"] == "audio/x-mulaw;rate=8000"
    assert "wss://voice.example.ngrok-free.app/ws/plivo" in (stream_el.text or "")

    dial_xml = build_transfer_dial_xml("+919822000111", "+912055550100")
    dial_root = ET.fromstring(dial_xml)
    number_el = dial_root.find("./Dial/Number")
    assert number_el is not None and number_el.text == "+919822000111"

    hangup_xml = build_hangup_speak_xml("Offline right now")
    hangup_root = ET.fromstring(hangup_xml)
    assert hangup_root.find("Hangup") is not None


def test_plivo_v3_signature_validation_and_ws_tokens():
    uri = "https://voice.example.ngrok-free.app/api/plivo/answer"
    params = {"CallUUID": "call-001", "From": "+919876543210", "To": "+912055550100"}
    nonce = "nonce-12345"
    token = "test-plivo-secret-token"
    sig = _sign_v3_with_sdk(uri, "POST", nonce, token, params)

    assert verify_plivo_v3_signature(uri, "POST", nonce, sig, token, params) is True
    assert verify_plivo_v3_signature(uri, "POST", nonce, "tampered", token, params) is False
    assert verify_plivo_v3_signature(uri, "POST", nonce, sig, "wrong-token", params) is False

    ws_tok = create_ws_token("call-001", "test-ws-signing-secret", ttl_seconds=60)
    decoded = verify_ws_token(ws_tok, "test-ws-signing-secret")
    assert decoded is not None and decoded["call_uuid"] == "call-001"
    assert verify_ws_token(ws_tok, "wrong-secret") is None


def test_plivo_answer_hangup_status_and_transfer_webhooks(client, admin_headers):
    uri_answer = "https://voice.example.ngrok-free.app/api/plivo/answer"
    params = {"CallUUID": "plivo-call-101", "From": "+919811112222", "To": "+912055550100"}
    nonce = "n-101"
    sig = _sign_v3_with_sdk(uri_answer, "POST", nonce, "test-plivo-secret-token", params)

    # Missing signature rejected
    bad_resp = client.post("/api/plivo/answer", data=params)
    assert bad_resp.status_code == 403

    # Valid signature returns <Stream> XML
    resp = client.post(
        "/api/plivo/answer",
        data=params,
        headers={"X-Plivo-Signature-V3": sig, "X-Plivo-Signature-V3-Nonce": nonce},
    )
    assert resp.status_code == 200
    assert "application/xml" in resp.headers["content-type"]
    root = ET.fromstring(resp.text)
    stream_el = root.find("Stream")
    assert stream_el is not None
    assert "wss://voice.example.ngrok-free.app/ws/plivo" in (stream_el.text or "")

    # Verify caller number is masked in DB
    calls_resp = client.get("/api/admin/calls", headers=admin_headers)
    assert calls_resp.status_code == 200
    call_row = next(c for c in calls_resp.json()["calls"] if c["call_uuid"] == "plivo-call-101")
    assert "9811112222" not in call_row["caller_masked"]
    assert call_row["caller_masked"].endswith("2222")

    # Status callback
    status_params = {"CallUUID": "plivo-call-101", "StreamId": "stream-999", "Event": "started"}
    status_sig = _sign_v3_with_sdk(
        "https://voice.example.ngrok-free.app/api/plivo/status",
        "POST",
        "n-102",
        "test-plivo-secret-token",
        status_params,
    )
    s_resp = client.post(
        "/api/plivo/status",
        data=status_params,
        headers={"X-Plivo-Signature-V3": status_sig, "X-Plivo-Signature-V3-Nonce": "n-102"},
    )
    assert s_resp.status_code == 200

    # Transfer XML endpoint
    t_params = {"CallUUID": "plivo-call-101"}
    t_sig = _sign_v3_with_sdk(
        "https://voice.example.ngrok-free.app/api/plivo/transfer-xml",
        "POST",
        "n-103",
        "test-plivo-secret-token",
        t_params,
    )
    t_resp = client.post(
        "/api/plivo/transfer-xml",
        data=t_params,
        headers={"X-Plivo-Signature-V3": t_sig, "X-Plivo-Signature-V3-Nonce": "n-103"},
    )
    assert t_resp.status_code == 200
    t_root = ET.fromstring(t_resp.text)
    assert t_root.find("./Dial/Number").text == "+919822000111"

    # Hangup webhook
    h_params = {"CallUUID": "plivo-call-101", "Duration": "45", "HangupCauseName": "normal_clearing"}
    h_sig = _sign_v3_with_sdk(
        "https://voice.example.ngrok-free.app/api/plivo/hangup",
        "POST",
        "n-104",
        "test-plivo-secret-token",
        h_params,
    )
    h_resp = client.post(
        "/api/plivo/hangup",
        data=h_params,
        headers={"X-Plivo-Signature-V3": h_sig, "X-Plivo-Signature-V3-Nonce": "n-104"},
    )
    assert h_resp.status_code == 200
    assert h_resp.json()["final_status"] == "completed"
