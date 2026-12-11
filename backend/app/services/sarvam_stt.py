"""Sarvam AI real-time streaming Speech-to-Text (`saaras:v4`) + mock provider for tests."""

import asyncio
import base64
import logging
from dataclasses import dataclass
from typing import AsyncIterator, Optional

from app.config import Settings
from app.telephony.audio_codec import pcm16_to_wav_bytes

logger = logging.getLogger(__name__)

try:
    from sarvamai import AsyncSarvamAI
except ImportError:  # pragma: no cover
    AsyncSarvamAI = None


@dataclass
class STTEvent:
    """Normalized streaming STT event."""

    event_type: str  # "partial", "final", "speech_start", "speech_end", "error"
    text: str = ""
    language_code: Optional[str] = None
    is_final: bool = False
    confidence: Optional[float] = None


class BaseSTTStream:
    """Async interface for a per-call streaming STT session."""

    is_mock: bool = False

    async def start(self) -> None:
        raise NotImplementedError

    async def send_audio(self, pcm16_8k_bytes: bytes) -> None:
        raise NotImplementedError

    async def commit_turn(self) -> None:
        """Signal end-of-utterance if manual endpointing is needed."""
        return None

    async def events(self) -> AsyncIterator[STTEvent]:
        raise NotImplementedError
        yield  # pragma: no cover

    async def close(self) -> None:
        raise NotImplementedError


class SarvamStreamingSTT(BaseSTTStream):
    """Real-time streaming STT client using Sarvam AI `saaras:v4` WebSocket API."""

    is_mock: bool = False

    def __init__(
        self,
        settings: Settings,
        language_code: str = "unknown",
        model: Optional[str] = None,
    ):
        if AsyncSarvamAI is None:
            raise RuntimeError("sarvamai package is not installed")
        self.settings = settings
        self.language_code = language_code or "unknown"
        self.model = model or settings.sarvam_stt_model or "saaras:v4"
        self._client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key)
        self._ws_cm = None
        self._ws = None
        self._queue: asyncio.Queue[Optional[STTEvent]] = asyncio.Queue()
        self._send_lock = asyncio.Lock()
        self._recv_task: Optional[asyncio.Task] = None
        self._closed = False

    async def start(self) -> None:
        await self._open_socket()
        self._recv_task = asyncio.create_task(self._receive_loop())

    async def _open_socket(self) -> None:
        # Sarvam saaras:v4 uses 'unknown' for automatic language identification
        lang_param = "unknown" if self.language_code in ("", "auto", "unknown") else self.language_code
        self._ws_cm = self._client.speech_to_text_streaming.connect(
            language_code=lang_param,
            model=self.model,
            mode="codemix",
            sample_rate="8000",
            high_vad_sensitivity="true",
            vad_signals="true",
            flush_signal="true",
            # Plivo provides native 8 kHz telephony audio. Keep that rate instead of
            # upsampling it; Sarvam supports 8 kHz input and this avoids invented samples.
            # The Python SDK's transcribe() message schema only accepts audio/wav.
            input_audio_codec="wav",
        )
        self._ws = await self._ws_cm.__aenter__()

    async def _receive_loop(self) -> None:
        retry_delay = 0.5
        try:
            while not self._closed:
                try:
                    async for message in self._ws:
                        if self._closed:
                            break
                        parsed = self._parse_message(message)
                        if parsed:
                            await self._queue.put(parsed)
                    if not self._closed:
                        raise ConnectionError("Sarvam STT socket closed")
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if self._closed:
                        break
                    logger.warning("Sarvam STT receive loop error; reconnecting: %s", exc)
                    await self._queue.put(STTEvent(event_type="error", text=str(exc)))
                finally:
                    if not self._closed and self._ws_cm is not None:
                        try:
                            await self._ws_cm.__aexit__(None, None, None)
                        except Exception:
                            pass
                        self._ws_cm = None
                        self._ws = None

                if self._closed:
                    break
                await asyncio.sleep(retry_delay)
                try:
                    await self._open_socket()
                    retry_delay = 0.5
                    logger.info("Sarvam STT reconnected")
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("Sarvam STT reconnect failed: %s", exc)
                    retry_delay = min(retry_delay * 2, 8.0)
        finally:
            await self._queue.put(None)

    def _parse_message(self, message) -> Optional[STTEvent]:
        # Handle both SDK typed objects and raw dict payloads gracefully
        if isinstance(message, dict):
            msg_type = message.get("type") or message.get("event") or ""
            data = message.get("data") if isinstance(message.get("data"), dict) else message
            signal_type = data.get("signal_type") or ""
            text = (data.get("transcript") or data.get("text") or "").strip()
            lang = data.get("language_code")
            is_final = bool(data.get("is_final") or msg_type in ("data", "final", "transcript_final"))
        else:
            msg_type = getattr(message, "type", "") or getattr(message, "event", "")
            data = getattr(message, "data", message)
            signal_type = getattr(data, "signal_type", "") or ""
            text = (getattr(data, "transcript", "") or getattr(data, "text", "") or "").strip()
            lang = getattr(data, "language_code", None)
            is_final = bool(getattr(data, "is_final", False) or msg_type in ("data", "final", "transcript_final"))

        if msg_type in ("speech_start", "START_SPEECH") or signal_type == "START_SPEECH":
            return STTEvent(event_type="speech_start")
        if msg_type in ("speech_end", "END_SPEECH") or signal_type == "END_SPEECH":
            return STTEvent(event_type="speech_end", text=text, language_code=lang, is_final=bool(text))
        if msg_type == "error":
            err_msg = getattr(data, "error", None) or (data.get("error") if isinstance(data, dict) else str(data))
            return STTEvent(event_type="error", text=str(err_msg or "STT error"))
        if text:
            return STTEvent(
                event_type="final" if is_final else "partial",
                text=text,
                language_code=lang,
                is_final=is_final,
            )
        return None

    async def send_audio(self, pcm16_8k_bytes: bytes) -> None:
        if self._closed or self._ws is None or not pcm16_8k_bytes:
            return
        wav_audio = pcm16_to_wav_bytes(pcm16_8k_bytes, sample_rate=8000)
        encoded = base64.b64encode(wav_audio).decode("ascii")
        try:
            async with self._send_lock:
                await self._ws.transcribe(audio=encoded, encoding="audio/wav", sample_rate=8000)
        except Exception as exc:
            logger.warning("Sarvam STT send_audio failed: %s", exc)
            await self._queue.put(STTEvent(event_type="error", text=str(exc)))

    async def commit_turn(self) -> None:
        if not self._closed and self._ws is not None:
            try:
                async with self._send_lock:
                    await self._ws.flush()
            except Exception:
                pass

    async def events(self) -> AsyncIterator[STTEvent]:
        while True:
            ev = await self._queue.get()
            if ev is None:
                break
            yield ev

    async def close(self) -> None:
        self._closed = True
        if self._recv_task:
            self._recv_task.cancel()
        if self._ws_cm is not None:
            try:
                await self._ws_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._ws_cm = None
            self._ws = None
        await self._queue.put(None)


class MockStreamingSTT(BaseSTTStream):
    """Deterministic mock STT stream for automated tests without Sarvam API credits."""

    is_mock: bool = True

    def __init__(self, scripted_utterances: Optional[list] = None):
        self._queue: asyncio.Queue[Optional[STTEvent]] = asyncio.Queue()
        self._scripted = list(scripted_utterances or [])
        self._packet_count = 0

    async def start(self) -> None:
        return None

    async def inject_transcript(self, text: str, language_code: str = "en-IN", is_final: bool = True) -> None:
        await self._queue.put(
            STTEvent(
                event_type="final" if is_final else "partial",
                text=text,
                language_code=language_code,
                is_final=is_final,
            )
        )

    async def send_audio(self, pcm16_8k_bytes: bytes) -> None:
        self._packet_count += 1
        if self._scripted and self._packet_count % 5 == 0:
            item = self._scripted.pop(0)
            await self.inject_transcript(
                text=item.get("text", ""),
                language_code=item.get("language_code", "en-IN"),
                is_final=True,
            )

    async def events(self) -> AsyncIterator[STTEvent]:
        while True:
            ev = await self._queue.get()
            if ev is None:
                break
            yield ev

    async def close(self) -> None:
        await self._queue.put(None)


def create_stt_stream(
    settings: Settings,
    language_code: str = "auto",
    model: Optional[str] = None,
) -> BaseSTTStream:
    """Factory returning live SarvamStreamingSTT when configured, else MockStreamingSTT."""
    if not settings.use_mock_providers and settings.has_sarvam_credentials and AsyncSarvamAI is not None:
        return SarvamStreamingSTT(settings=settings, language_code=language_code, model=model)
    return MockStreamingSTT()
