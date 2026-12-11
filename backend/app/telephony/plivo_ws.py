"""Plivo bidirectional WebSocket protocol message parsers and builders."""

import base64
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class PlivoStreamStart:
    stream_id: str
    call_id: str
    account_id: str
    encoding: str
    sample_rate: int


@dataclass
class PlivoMediaPacket:
    payload_bytes: bytes
    track: str
    timestamp: Optional[str]
    chunk: Optional[int]


def parse_plivo_ws_message(message: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize Plivo WebSocket events (`start`, `media`, `stop`, `dtmf`, `playedStream`)."""
    event = message.get("event", "")
    if event == "start":
        start = message.get("start", {}) or {}
        media_fmt = start.get("mediaFormat", {}) or {}
        return {
            "event": "start",
            "data": PlivoStreamStart(
                stream_id=str(start.get("streamId") or message.get("streamId") or ""),
                call_id=str(start.get("callId") or start.get("callUuid") or message.get("callId") or ""),
                account_id=str(start.get("accountId") or ""),
                encoding=str(media_fmt.get("encoding") or "audio/x-mulaw"),
                sample_rate=int(media_fmt.get("sampleRate") or 8000),
            ),
        }

    if event == "media":
        media = message.get("media", {}) or {}
        raw_b64 = media.get("payload", "")
        decoded = base64.b64decode(raw_b64) if raw_b64 else b""
        return {
            "event": "media",
            "data": PlivoMediaPacket(
                payload_bytes=decoded,
                track=str(media.get("track") or "inbound"),
                timestamp=media.get("timestamp"),
                chunk=media.get("chunk"),
            ),
        }

    if event == "stop":
        return {"event": "stop", "data": message.get("stop", {})}

    if event == "dtmf":
        return {"event": "dtmf", "data": message.get("dtmf", {})}

    return {"event": event, "data": message}


def build_play_audio_event(
    audio_bytes: bytes,
    stream_id: str = "",
    content_type: str = "audio/x-mulaw",
    sample_rate: int = 8000,
) -> Dict[str, Any]:
    """Construct a Plivo `playAudio` WebSocket JSON event."""
    payload: Dict[str, Any] = {
        "event": "playAudio",
        "media": {
            "contentType": content_type,
            "sampleRate": sample_rate,
            "payload": base64.b64encode(audio_bytes).decode("ascii"),
        },
    }
    if stream_id:
        payload["streamId"] = stream_id
    return payload


def build_clear_audio_event(stream_id: str) -> Dict[str, Any]:
    """Construct a Plivo `clearAudio` WebSocket JSON event to interrupt queued outbound playback."""
    return {
        "event": "clearAudio",
        "streamId": stream_id,
    }
