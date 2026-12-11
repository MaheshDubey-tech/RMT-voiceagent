"""Sarvam AI Bulbul streaming Text-to-Speech client (per-call persistent WS + one-shot) and mock provider."""

import base64
import logging
import math
import struct
from typing import AsyncIterator, Optional

from app.config import Settings
from app.telephony.audio_codec import pcm16_to_mulaw_8k, strip_wav_header_if_present

logger = logging.getLogger(__name__)

try:
    from sarvamai import AsyncSarvamAI, AudioOutput, ErrorResponse, EventResponse
except ImportError:  # pragma: no cover
    AsyncSarvamAI = None
    AudioOutput = None
    ErrorResponse = None
    EventResponse = None


class BaseTTSService:
    """Async interface for streaming text-to-speech synthesis."""

    is_mock: bool = False

    async def synthesize_stream(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
        output_codec: str = "mulaw",
        sample_rate: int = 8000,
    ) -> AsyncIterator[bytes]:
        raise NotImplementedError
        yield  # pragma: no cover

    def open_call_session(
        self,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
    ) -> Optional["SarvamPersistentTTSSession"]:
        """Optional persistent WebSocket TTS session for zero-handshake multi-sentence telephony."""
        return None


class SarvamPersistentTTSSession:
    """Keeps one Sarvam Bulbul WebSocket open per live call to eliminate per-sentence handshake latency."""

    def __init__(self, client: "AsyncSarvamAI", settings: Settings, language_code: str, speaker: Optional[str]):
        self.client = client
        self.settings = settings
        self.language_code = language_code if language_code in ("en-IN", "hi-IN", "mr-IN") else "en-IN"
        self.speaker = speaker or settings.sarvam_tts_voice or "simran_en_customer"
        self.model = settings.sarvam_tts_model or "bulbul:v4-flash"
        self._cm = None
        self._ws = None
        self._configured_lang: Optional[str] = None

    async def _ensure_connected(self, target_lang: str, speaker: str) -> None:
        if self._ws is None:
            self._cm = self.client.text_to_speech_streaming.connect(
                model=self.model,
                send_completion_event="true",
            )
            self._ws = await self._cm.__aenter__()
            self._configured_lang = None

        if self._configured_lang != target_lang:
            cfg = {
                "target_language_code": target_lang,
                "speaker": speaker,
                "output_audio_codec": "mulaw",
                "speech_sample_rate": 8000,
                "enable_preprocessing": True,
                "min_buffer_size": 40,
            }
            if "v4" in self.model:
                cfg["pace"] = 1.0
            await self._ws.configure(**cfg)
            self._configured_lang = target_lang

    async def synthesize_utterance(
        self, text: str, language_code: str = "en-IN", speaker: Optional[str] = None
    ) -> AsyncIterator[bytes]:
        if not (text or "").strip():
            return
        target_lang = language_code if language_code in ("en-IN", "hi-IN", "mr-IN") else "en-IN"
        chosen_speaker = speaker or self.speaker

        for attempt in range(2):
            try:
                await self._ensure_connected(target_lang, chosen_speaker)
                await self._ws.convert(text[:2500])
                await self._ws.flush()

                async for message in self._ws:
                    if AudioOutput is not None and isinstance(message, AudioOutput):
                        raw_audio = base64.b64decode(message.data.audio)
                        if raw_audio.startswith(b"RIFF"):
                            pcm, rate = strip_wav_header_if_present(raw_audio)
                            yield pcm16_to_mulaw_8k(pcm, rate)
                        else:
                            yield raw_audio
                    elif EventResponse is not None and isinstance(message, EventResponse):
                        if getattr(getattr(message, "data", None), "event_type", "") == "final":
                            break
                    elif ErrorResponse is not None and isinstance(message, ErrorResponse):
                        logger.warning("Sarvam persistent TTS error: %s", getattr(message, "data", message))
                        break
                return
            except Exception as exc:
                logger.warning("Sarvam persistent TTS attempt %d failed (%s); resetting socket", attempt + 1, exc)
                await self.close()
                if attempt == 1:
                    raise

    async def close(self) -> None:
        if self._cm is not None:
            try:
                await self._cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._cm = None
            self._ws = None
            self._configured_lang = None


class SarvamBulbulTTS(BaseTTSService):
    """Streaming TTS client using Sarvam AI Bulbul (`bulbul:v4-flash` / `bulbul:v3`)."""

    is_mock: bool = False

    def __init__(self, settings: Settings):
        if AsyncSarvamAI is None:
            raise RuntimeError("sarvamai package is not installed")
        self.settings = settings
        self.client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key)

    def open_call_session(
        self,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
    ) -> SarvamPersistentTTSSession:
        return SarvamPersistentTTSSession(self.client, self.settings, language_code, speaker)

    async def synthesize_stream(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
        output_codec: str = "mulaw",
        sample_rate: int = 8000,
    ) -> AsyncIterator[bytes]:
        if not (text or "").strip():
            return

        model = self.settings.sarvam_tts_model or "bulbul:v4-flash"
        chosen_speaker = speaker or self.settings.sarvam_tts_voice or "simran_en_customer"
        target_lang = language_code if language_code in ("en-IN", "hi-IN", "mr-IN") else "en-IN"

        async with self.client.text_to_speech_streaming.connect(
            model=model,
            send_completion_event="true",
        ) as ws:
            config_kwargs = {
                "target_language_code": target_lang,
                "speaker": chosen_speaker,
                "output_audio_codec": output_codec,
                "speech_sample_rate": sample_rate,
                "enable_preprocessing": True,
                "min_buffer_size": 40,
            }
            if "v4" in model:
                config_kwargs["pace"] = 1.0

            await ws.configure(**config_kwargs)
            await ws.convert(text[:2500])
            await ws.flush()

            async for message in ws:
                if AudioOutput is not None and isinstance(message, AudioOutput):
                    raw_audio = base64.b64decode(message.data.audio)
                    if output_codec == "mulaw":
                        if raw_audio.startswith(b"RIFF"):
                            pcm, rate = strip_wav_header_if_present(raw_audio)
                            yield pcm16_to_mulaw_8k(pcm, rate)
                        else:
                            yield raw_audio
                    else:
                        yield raw_audio
                elif EventResponse is not None and isinstance(message, EventResponse):
                    event_type = getattr(getattr(message, "data", None), "event_type", "")
                    if event_type == "final":
                        break
                elif ErrorResponse is not None and isinstance(message, ErrorResponse):
                    logger.warning("Sarvam TTS stream error: %s", getattr(message, "data", message))
                    break


class MockBulbulTTS(BaseTTSService):
    """Deterministic offline TTS generator producing valid 8kHz mu-law or 16kHz PCM audio."""

    is_mock: bool = True

    async def synthesize_stream(
        self,
        text: str,
        language_code: str = "en-IN",
        speaker: Optional[str] = None,
        output_codec: str = "mulaw",
        sample_rate: int = 8000,
    ) -> AsyncIterator[bytes]:
        if not (text or "").strip():
            return

        duration_sec = min(0.35, max(0.08, len(text) * 0.004))
        total_samples = int(sample_rate * duration_sec)
        pcm_frames = bytearray()
        for i in range(total_samples):
            val = int(4000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            pcm_frames.extend(struct.pack("<h", val))

        raw_pcm = bytes(pcm_frames)
        if output_codec == "mulaw":
            yield pcm16_to_mulaw_8k(raw_pcm, sample_rate)
        else:
            yield raw_pcm


def create_tts_service(settings: Settings) -> BaseTTSService:
    """Factory returning live SarvamBulbulTTS when configured, else MockBulbulTTS."""
    if not settings.use_mock_providers and settings.has_sarvam_credentials and AsyncSarvamAI is not None:
        return SarvamBulbulTTS(settings)
    return MockBulbulTTS()
