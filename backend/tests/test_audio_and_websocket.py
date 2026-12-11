"""Tests for audio codec conversion, Plivo WebSocket streaming, barge-in interruption, concurrent calls, and cleanup."""

import asyncio
import base64
import math
import struct

import pytest

from app.api.dependencies import get_container
from app.security.plivo_auth import create_ws_token
from app.services.sarvam_stt import MockStreamingSTT
from app.telephony.audio_codec import (
    chunk_bytes,
    compute_pcm16_rms,
    mulaw_8k_to_pcm16_16k,
    mulaw_to_pcm16,
    pcm16_to_mulaw,
    pcm16_to_mulaw_8k,
    pcm16_to_wav_bytes,
    strip_wav_header_if_present,
)
from app.telephony.plivo_ws import build_clear_audio_event, build_play_audio_event, parse_plivo_ws_message
from app.voice.pipeline import CallSession
from app.voice.vad import AdaptiveEnergyVAD


def _generate_pcm_sine(freq: float = 440.0, rate: int = 8000, duration_s: float = 0.1, amp: int = 8000) -> bytes:
    n = int(rate * duration_s)
    return b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))


def test_audio_codec_roundtrip_and_resampling():
    pcm_8k = _generate_pcm_sine(440.0, rate=8000, duration_s=0.1, amp=10000)
    mulaw = pcm16_to_mulaw(pcm_8k)
    assert len(mulaw) == len(pcm_8k) // 2

    decoded_pcm = mulaw_to_pcm16(mulaw)
    assert len(decoded_pcm) == len(pcm_8k)
    assert compute_pcm16_rms(decoded_pcm) > 4000

    pcm_16k = mulaw_8k_to_pcm16_16k(mulaw)
    assert len(pcm_16k) == len(pcm_8k) * 2

    back_mulaw = pcm16_to_mulaw_8k(pcm_16k, src_rate=16000)
    assert len(back_mulaw) == len(mulaw)

    wav = pcm16_to_wav_bytes(pcm_16k, sample_rate=16000)
    stripped, detected_rate = strip_wav_header_if_present(wav)
    assert detected_rate == 16000
    assert stripped == pcm_16k

    frames = chunk_bytes(mulaw, 160)
    assert len(frames) == 5 and all(len(f) == 160 for f in frames)


def test_plivo_ws_protocol_and_vad_barge_in():
    start_evt = parse_plivo_ws_message(
        {
            "event": "start",
            "start": {
                "streamId": "str-1",
                "callId": "call-1",
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
            },
        }
    )
    assert start_evt["event"] == "start"
    assert start_evt["data"].stream_id == "str-1"

    play_evt = build_play_audio_event(b"\xff\x00", stream_id="str-1")
    assert play_evt["event"] == "playAudio"
    assert play_evt["media"]["sampleRate"] == 8000

    clear_evt = build_clear_audio_event("str-1")
    assert clear_evt == {"event": "clearAudio", "streamId": "str-1"}

    vad = AdaptiveEnergyVAD(min_speech_rms=450.0, onset_frames=3)
    quiet = pcm16_to_mulaw(_generate_pcm_sine(440.0, rate=8000, duration_s=0.02, amp=30))
    loud = pcm16_to_mulaw(_generate_pcm_sine(440.0, rate=8000, duration_s=0.02, amp=9000))

    assert vad.process_mulaw_frame(quiet).speech_started is False
    assert vad.process_mulaw_frame(loud).speech_started is False
    assert vad.process_mulaw_frame(loud).speech_started is False
    assert vad.process_mulaw_frame(loud).speech_started is True


def test_websocket_streaming_requires_auth_and_handles_audio_and_cleanup(client):
    # Unauthorized WS rejected
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/plivo?token=invalid&call_uuid=bad"):
            pass

    token = create_ws_token("ws-call-1", "test-ws-signing-secret")
    loud_mulaw = pcm16_to_mulaw(_generate_pcm_sine(440.0, rate=8000, duration_s=0.02, amp=9000))
    b64_chunk = base64.b64encode(loud_mulaw).decode("ascii")

    with client.websocket_connect(f"/ws/plivo?token={token}&call_uuid=ws-call-1") as ws:
        ws.send_json(
            {
                "event": "start",
                "start": {
                    "streamId": "stream-ws-1",
                    "callId": "ws-call-1",
                    "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
                },
            }
        )
        # First outbound greeting playAudio frame arrives
        msg = ws.receive_json()
        assert msg["event"] == "playAudio"

        # Simulate caller barge-in with loud speech frames -> triggers clearAudio
        for _ in range(6):
            ws.send_json({"event": "media", "media": {"payload": b64_chunk, "track": "inbound"}})

        events_seen = []
        for _ in range(15):
            ev = ws.receive_json()
            events_seen.append(ev["event"])
            if "clearAudio" in events_seen:
                break
        assert "clearAudio" in events_seen

        ws.send_json({"event": "stop", "stop": {"callId": "ws-call-1"}})


@pytest.mark.asyncio
async def test_concurrent_calls_and_cleanup():
    container = get_container()

    class FakeWS:
        def __init__(self, call_id: str):
            self.call_id = call_id
            self.sent = []
            self.incoming = asyncio.Queue()

        async def send_json(self, payload: dict):
            self.sent.append(payload)

        async def receive_json(self):
            return await self.incoming.get()

    ws1 = FakeWS("conc-1")
    ws2 = FakeWS("conc-2")
    stt1 = MockStreamingSTT()
    stt2 = MockStreamingSTT()

    s1 = CallSession(ws1, "conc-1", container.settings, container.repo, container.agent, container.tts, container.plivo_client, stt1)
    s2 = CallSession(ws2, "conc-2", container.settings, container.repo, container.agent, container.tts, container.plivo_client, stt2)
    container.session_manager.register(s1)
    container.session_manager.register(s2)
    assert container.session_manager.active_count >= 2

    await ws1.incoming.put({"event": "start", "start": {"streamId": "s1", "callId": "conc-1"}})
    await ws2.incoming.put({"event": "start", "start": {"streamId": "s2", "callId": "conc-2"}})

    t1 = asyncio.create_task(s1.run())
    t2 = asyncio.create_task(s2.run())
    await asyncio.sleep(0.15)
    await stt1.inject_transcript("Which doctors are available today?", "en-IN")
    await stt2.inject_transcript("Aaj kaunse doctor available hain?", "hi-IN")
    await asyncio.sleep(0.25)

    await ws1.incoming.put({"event": "stop"})
    await ws2.incoming.put({"event": "stop"})
    await asyncio.gather(t1, t2)

    container.session_manager.unregister("conc-1")
    container.session_manager.unregister("conc-2")

    assert s1.state.current_language == "en-IN"
    assert s2.state.current_language == "hi-IN"
    c1 = await container.repo.get_call_by_uuid("conc-1")
    c2 = await container.repo.get_call_by_uuid("conc-2")
    assert c1["status"] == "completed"
    assert c2["status"] == "completed"
