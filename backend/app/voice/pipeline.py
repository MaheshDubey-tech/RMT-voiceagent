"""Low-latency asynchronous bidirectional voice pipeline: Plivo WS <-> Sarvam STT <-> Gemini <-> Persistent Sarvam TTS."""

import asyncio
import logging
import re
import time
from datetime import datetime, timezone
from typing import Callable, Dict, Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.agents.college_agent import CallConversationState, CollegeEnquiryAgent
from app.config import Settings
from app.database.repository import DatabaseRepository
from app.services.sarvam_stt import BaseSTTStream, create_stt_stream
from app.services.sarvam_tts import BaseTTSService, SarvamPersistentTTSSession
from app.telephony.audio_codec import chunk_bytes, mulaw_8k_to_pcm16_16k
from app.telephony.plivo_client import PlivoTelephonyClient
from app.telephony.plivo_ws import (
    PlivoMediaPacket,
    PlivoStreamStart,
    build_clear_audio_event,
    build_play_audio_event,
    parse_plivo_ws_message,
)
from app.voice.vad import AdaptiveEnergyVAD

logger = logging.getLogger(__name__)
_GREETING_AUDIO_CACHE: Dict[str, bytes] = {}


class CallSession:
    """Manages one concurrent active Plivo telephone call with persistent TTS socket & sentence pipelining."""

    def __init__(
        self,
        websocket: WebSocket,
        call_uuid: str,
        settings: Settings,
        repo: DatabaseRepository,
        agent: CollegeEnquiryAgent,
        tts: BaseTTSService,
        plivo_client: PlivoTelephonyClient,
        stt_stream: Optional[BaseSTTStream] = None,
    ):
        self.websocket = websocket
        self.call_uuid = call_uuid
        self.settings = settings
        self.repo = repo
        self.agent = agent
        self.tts = tts
        self.plivo_client = plivo_client
        self.stt = stt_stream or create_stt_stream(settings=settings, language_code="auto")
        self._tts_session: Optional[SarvamPersistentTTSSession] = None

        self.stream_id: str = ""
        self.started_at = time.monotonic()
        self.last_caller_activity = time.monotonic()
        self.last_ai_finished_at = time.monotonic()
        self.silence_prompts_sent = 0

        self.vad = AdaptiveEnergyVAD()
        self.state: Optional[CallConversationState] = None
        self.is_speaking: bool = False
        self.closed: bool = False

        self._ws_send_lock = asyncio.Lock()
        self._interrupt_lock = asyncio.Lock()
        self._response_task: Optional[asyncio.Task] = None
        self._interrupt_task: Optional[asyncio.Task] = None
        self._pending_turn_task: Optional[asyncio.Task] = None
        self._pending_turn_text = ""
        self._pending_turn_language: Optional[str] = None
        self._pending_turn_received_at: Optional[float] = None
        self._stt_consumer_task: Optional[asyncio.Task] = None
        self._stt_sender_task: Optional[asyncio.Task] = None
        self._stt_audio_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=32)
        self._watchdog_task: Optional[asyncio.Task] = None
        self._agent_cfg: Dict = {}
        self._call_db_row: Dict = {}
        self._stt_pcm_buffer = bytearray()
        self._last_final_transcript = ""
        self._last_final_transcript_at = 0.0

    async def _send_json(self, payload: dict) -> None:
        if self.closed:
            return
        async with self._ws_send_lock:
            try:
                await self.websocket.send_json(payload)
            except Exception as exc:
                logger.debug("WebSocket send_json failed for call=%s: %s", self.call_uuid, exc)

    async def interrupt_playback(self) -> None:
        """Cancel active LLM/TTS response task and flush Plivo's playback queue immediately."""
        async with self._interrupt_lock:
            task = self._response_task
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            if self._response_task is task:
                self._response_task = None
            self.is_speaking = False
            if self.stream_id:
                await self._send_json(build_clear_audio_event(self.stream_id))

    def _schedule_playback_interrupt(self) -> None:
        if self._interrupt_task is None or self._interrupt_task.done():
            self._interrupt_task = asyncio.create_task(self.interrupt_playback())

    async def _stt_sender_loop(self) -> None:
        """Send audio to STT separately so a slow provider cannot stall Plivo reads."""
        while not self.closed:
            pcm_chunk = await self._stt_audio_queue.get()
            try:
                await self.stt.send_audio(pcm_chunk)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("STT audio send failed for call=%s: %s", self.call_uuid, exc)
            finally:
                self._stt_audio_queue.task_done()

    async def _commit_stt_turn(self) -> None:
        await self._stt_audio_queue.join()
        await self.stt.commit_turn()

    def _accept_final_transcript(self, text: str, language: Optional[str]) -> None:
        text = (text or "").strip()
        transcript_key = re.sub(r"[^\w]+", " ", text.casefold()).strip()
        event_time = time.monotonic()
        if (
            not transcript_key
            or (transcript_key == self._last_final_transcript and event_time - self._last_final_transcript_at < 2.0)
        ):
            logger.debug("Ignored duplicate or empty final STT event for call=%s", self.call_uuid)
            return
        self._last_final_transcript = transcript_key
        self._last_final_transcript_at = event_time
        logger.info(
            "Caller transcript finalized call=%s chars=%d language=%s",
            self.call_uuid,
            len(text),
            language or "auto",
        )
        self._queue_final_transcript(text, language)

    @staticmethod
    def _merge_final_transcripts(first: str, second: str) -> str:
        """Merge rapid STT revisions without repeating their shared words."""
        first_words = first.split()
        second_words = second.split()
        first_norm = re.sub(r"[^\w]+", " ", first.casefold()).strip()
        second_norm = re.sub(r"[^\w]+", " ", second.casefold()).strip()
        if not first_norm:
            return second
        if not second_norm:
            return first
        if second_norm.startswith(first_norm):
            return second
        if first_norm.startswith(second_norm):
            return first

        first_keys = [re.sub(r"[^\w]+", "", word.casefold()) for word in first_words]
        second_keys = [re.sub(r"[^\w]+", "", word.casefold()) for word in second_words]
        overlap = min(len(first_keys), len(second_keys))
        while overlap and first_keys[-overlap:] != second_keys[:overlap]:
            overlap -= 1
        return " ".join(first_words + second_words[overlap:]).strip()

    def _queue_final_transcript(self, text: str, language: Optional[str]) -> None:
        """Wait briefly for final STT revisions, then start one response for the turn."""
        text = (text or "").strip()
        if not text or self.closed:
            return
        self._pending_turn_text = (
            self._merge_final_transcripts(self._pending_turn_text, text)
            if self._pending_turn_text
            else text
        )
        self._pending_turn_language = language or self._pending_turn_language
        if self._pending_turn_received_at is None:
            self._pending_turn_received_at = time.perf_counter()
        if self._pending_turn_task and not self._pending_turn_task.done():
            self._pending_turn_task.cancel()
        self._pending_turn_task = asyncio.create_task(self._dispatch_final_transcript())

    async def _dispatch_final_transcript(self) -> None:
        try:
            # Keep the coalescing window short; it is only for adjacent STT
            # finals generated at the end of one utterance.
            await asyncio.sleep(0.15)
            transcript = self._pending_turn_text
            language = self._pending_turn_language
            received_at = self._pending_turn_received_at
            self._pending_turn_text = ""
            self._pending_turn_language = None
            self._pending_turn_received_at = None
            if not transcript or self.closed:
                return
            await self.interrupt_playback()
            if not self.closed:
                self._response_task = asyncio.create_task(
                    self._handle_caller_turn(transcript, language, received_at)
                )
        except asyncio.CancelledError:
            return

    async def _speak_text(
        self,
        text: str,
        language_code: str,
        speaker: str,
        on_first_audio: Optional[Callable[[], None]] = None,
    ) -> Optional[int]:
        """Stream synthesized audio frames via persistent TTS socket in 20ms (160-byte) mu-law chunks."""
        if not text or self.closed:
            return None
        first_chunk_ms: Optional[int] = None
        t0 = time.perf_counter()

        audio_iter = (
            self._tts_session.synthesize_utterance(text=text, language_code=language_code, speaker=speaker)
            if self._tts_session is not None
            else self.tts.synthesize_stream(
                text=text,
                language_code=language_code,
                speaker=speaker,
                output_codec="mulaw",
                sample_rate=8000,
            )
        )

        self.is_speaking = True
        try:
            async for audio_bytes in audio_iter:
                for frame in chunk_bytes(audio_bytes, 160):
                    if self.closed:
                        return first_chunk_ms
                    if first_chunk_ms is None:
                        first_chunk_ms = int((time.perf_counter() - t0) * 1000)
                    await self._send_json(
                        build_play_audio_event(
                            audio_bytes=frame,
                            stream_id=self.stream_id,
                            content_type="audio/x-mulaw",
                            sample_rate=8000,
                        )
                    )
                    if first_chunk_ms is not None and on_first_audio is not None:
                        on_first_audio()
                        on_first_audio = None
                    await asyncio.sleep(0.02)
            return first_chunk_ms
        finally:
            self.is_speaking = False

    async def _handle_greeting(self) -> None:
        """Play initial welcome greeting introducing the RMT AI assistant (cached for 0ms startup)."""
        self.is_speaking = True
        try:
            welcome = self._agent_cfg.get(
                "welcome_message",
                "Hi, I'm Rainbow Media Tech's AI assistant. How can I help you today?",
            )
            if self._agent_cfg.get("enable_transcript_storage") and self.state and self.state.consent_transcript_storage:
                welcome = f"{welcome} Please note that this call transcript may be stored to help improve our service."
            speaker = self._agent_cfg.get("tts_voice", self.settings.sarvam_tts_voice)
            lang = self._agent_cfg.get("default_language", "en-IN")
            cache_key = f"{lang}:{speaker}:{welcome}"

            cached = _GREETING_AUDIO_CACHE.get(cache_key)
            if cached:
                for frame in chunk_bytes(cached, 160):
                    if self.closed:
                        return
                    await self._send_json(
                        build_play_audio_event(
                            audio_bytes=frame,
                            stream_id=self.stream_id,
                            content_type="audio/x-mulaw",
                            sample_rate=8000,
                        )
                    )
                    await asyncio.sleep(0.02)
            else:
                collected = bytearray()
                audio_iter = (
                    self._tts_session.synthesize_utterance(text=welcome, language_code=lang, speaker=speaker)
                    if self._tts_session is not None
                    else self.tts.synthesize_stream(
                        text=welcome,
                        language_code=lang,
                        speaker=speaker,
                        output_codec="mulaw",
                        sample_rate=8000,
                    )
                )
                async for audio_bytes in audio_iter:
                    collected.extend(audio_bytes)
                    for frame in chunk_bytes(audio_bytes, 160):
                        if self.closed:
                            return
                        await self._send_json(
                            build_play_audio_event(
                                audio_bytes=frame,
                                stream_id=self.stream_id,
                                content_type="audio/x-mulaw",
                                sample_rate=8000,
                            )
                        )
                        await asyncio.sleep(0.02)
                if collected and not self.tts.is_mock:
                    _GREETING_AUDIO_CACHE[cache_key] = bytes(collected)
        except asyncio.CancelledError:
            pass
        finally:
            self.is_speaking = False
            self.last_ai_finished_at = time.monotonic()

    async def _handle_caller_turn(
        self,
        transcript: str,
        stt_lang: Optional[str],
        caller_turn_received_at: Optional[float] = None,
    ) -> None:
        """Overlap LLM sentence generation with TTS audio playback to minimize first-audio latency."""
        if not self.state or self.closed:
            return

        turn_start = caller_turn_received_at or time.perf_counter()
        latency_index = len(self.state.latencies_ms)
        speaker = self._agent_cfg.get("tts_voice", self.settings.sarvam_tts_voice)
        sentence_queue: asyncio.Queue[Optional[tuple]] = asyncio.Queue()
        first_audio_sent = False
        measured_response_latency_ms: Optional[int] = None
        final_output = None

        def _mark_first_audio() -> None:
            nonlocal first_audio_sent, measured_response_latency_ms
            if first_audio_sent:
                return
            first_audio_sent = True
            measured_response_latency_ms = int((time.perf_counter() - turn_start) * 1000)
            logger.info(
                "First caller audio sent call=%s latency_ms=%d",
                self.call_uuid,
                measured_response_latency_ms,
            )

        async def _producer() -> None:
            nonlocal final_output
            try:
                async for item in self.agent.process_turn_stream(
                    state=self.state,
                    raw_user_text=transcript,
                    stt_language_code=stt_lang,
                ):
                    if item.get("type") == "sentence":
                        await sentence_queue.put((item["text"], item["language"]))
                    elif item.get("type") == "complete":
                        final_output = item["output"]
            finally:
                await sentence_queue.put(None)

        producer_task = asyncio.create_task(_producer())

        try:
            while True:
                entry = await sentence_queue.get()
                if entry is None:
                    break
                sentence, lang = entry
                await self._speak_text(sentence, lang, speaker, on_first_audio=_mark_first_audio)

            await producer_task

            if final_output:
                if measured_response_latency_ms is not None and len(self.state.latencies_ms) > latency_index:
                    self.state.latencies_ms[-1] = measured_response_latency_ms

                if (
                    self._agent_cfg.get("enable_transcript_storage", False)
                    and self.state.consent_transcript_storage
                    and self._call_db_row.get("id")
                ):
                    retention = int(self._agent_cfg.get("transcript_retention_days", 30))
                    await self.repo.append_transcript_turn(
                        call_id=self._call_db_row["id"],
                        call_uuid=self.call_uuid,
                        turn_index=self.state.turn_index * 2 - 1,
                        speaker="caller",
                        language=final_output.language,
                        content=transcript,
                        retention_days=retention,
                    )
                    await self.repo.append_transcript_turn(
                        call_id=self._call_db_row["id"],
                        call_uuid=self.call_uuid,
                        turn_index=self.state.turn_index * 2,
                        speaker="agent",
                        language=final_output.language,
                        content=final_output.reply_text,
                        latency_ms=measured_response_latency_ms or final_output.latency_ms,
                        retention_days=retention,
                    )

                if final_output.transfer_requested:
                    transfer_num = (
                        self._agent_cfg.get("human_transfer_number")
                        or self.settings.college_human_transfer_number
                    )
                    if transfer_num:
                        aleg_url = f"{self.settings.public_backend_url.rstrip('/')}/api/plivo/transfer-xml"
                        await self.plivo_client.transfer_call(self.call_uuid, aleg_url)
                        await self.repo.upsert_call(
                            {
                                "call_uuid": self.call_uuid,
                                "status": "transferred",
                                "transferred_to": transfer_num,
                            }
                        )
                elif final_output.end_call_requested:
                    await asyncio.sleep(0.25)
                    await self.plivo_client.hangup_call(self.call_uuid)
                    self.closed = True

        except asyncio.CancelledError:
            producer_task.cancel()
            try:
                await producer_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            logger.info("Response task cancelled due to caller barge-in on call=%s", self.call_uuid)
        except Exception as exc:
            logger.error("Error in caller turn pipeline call=%s: %s", self.call_uuid, exc)
        finally:
            self.is_speaking = False
            self.last_ai_finished_at = time.monotonic()

    async def _stt_consumer_loop(self) -> None:
        try:
            async for ev in self.stt.events():
                if self.closed:
                    break
                if ev.event_type == "speech_start":
                    self.last_caller_activity = time.monotonic()
                    self.silence_prompts_sent = 0
                    # Sarvam's VAD can mistake speaker echo for caller speech.
                    # The local energy VAD handles low-latency barge-in from the
                    # actual inbound audio; final STT still interrupts on a real turn.
                elif ev.event_type == "speech_end":
                    self.last_caller_activity = time.monotonic()
                    self.silence_prompts_sent = 0
                    # A quiet caller can fall below our local energy detector. Trust the
                    # STT provider's own end-of-speech signal to force a final transcript.
                    await self._commit_stt_turn()
                    if ev.is_final and ev.text:
                        self._accept_final_transcript(ev.text, ev.language_code)
                elif ev.event_type in ("partial", "final"):
                    self.last_caller_activity = time.monotonic()
                    self.silence_prompts_sent = 0
                    if ev.is_final and ev.text:
                        self._accept_final_transcript(ev.text, ev.language_code)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.warning("STT consumer loop stopped for call=%s: %s", self.call_uuid, exc)

    async def _watchdog_loop(self) -> None:
        silence_timeout = int(
            self._agent_cfg.get("silence_timeout_seconds", self.settings.silence_timeout_seconds)
        )
        max_duration = int(
            self._agent_cfg.get("max_call_duration_seconds", self.settings.max_call_duration_seconds)
        )
        speaker = self._agent_cfg.get("tts_voice", self.settings.sarvam_tts_voice)

        try:
            while not self.closed:
                await asyncio.sleep(1.0)
                now = time.monotonic()

                if now - self.started_at >= max_duration:
                    await self._speak_text(
                        "We have reached the maximum call duration. Please call back anytime. Goodbye!",
                        self.state.current_language if self.state else "en-IN",
                        speaker,
                    )
                    await self.plivo_client.hangup_call(self.call_uuid)
                    self.closed = True
                    break

                if not self.is_speaking and not self.vad.in_speech:
                    idle_since = max(self.last_caller_activity, self.last_ai_finished_at)
                    if now - idle_since >= silence_timeout:
                        self.silence_prompts_sent += 1
                        self.last_caller_activity = now
                        if self.silence_prompts_sent == 1:
                            self._response_task = asyncio.create_task(
                                self._speak_text(
                                    "Are you still there? Would you like to hear about Rainbow Media Tech services or arrange a callback?",
                                    self.state.current_language if self.state else "en-IN",
                                    speaker,
                                )
                            )
                        elif self.silence_prompts_sent >= 2:
                            await self._speak_text(
                                "I have not heard a response, so I will disconnect now. Thank you for calling Rainbow Media Tech. Goodbye.",
                                self.state.current_language if self.state else "en-IN",
                                speaker,
                            )
                            await self.plivo_client.hangup_call(self.call_uuid)
                            self.closed = True
                            break
        except asyncio.CancelledError:
            pass

    async def run(self) -> None:
        self._agent_cfg, existing_call, company_info = await asyncio.gather(
            self.repo.get_agent_settings(),
            self.repo.get_call_by_uuid(self.call_uuid),
            self.repo.get_active_college(),
        )
        consent = bool(existing_call.get("consent_transcript_storage", False)) if existing_call else False
        self.state = await self.agent.create_state(
            call_uuid=self.call_uuid,
            consent_transcript_storage=consent,
            agent_settings=self._agent_cfg,
            company_info=company_info,
        )

        self._tts_session = self.tts.open_call_session(
            language_code=self._agent_cfg.get("default_language", "en-IN"),
            speaker=self._agent_cfg.get("tts_voice", self.settings.sarvam_tts_voice),
        )
        if existing_call:
            self._call_db_row = existing_call
            await self.stt.start()
        else:
            self._call_db_row, _ = await asyncio.gather(
                self.repo.upsert_call(
                    {
                        "call_uuid": self.call_uuid,
                        "caller_masked": "unknown",
                        "status": "in_progress",
                    }
                ),
                self.stt.start(),
            )
        self._stt_sender_task = asyncio.create_task(self._stt_sender_loop())
        self._stt_consumer_task = asyncio.create_task(self._stt_consumer_loop())
        self._watchdog_task = asyncio.create_task(self._watchdog_loop())

        try:
            while not self.closed:
                raw_msg = await self.websocket.receive_json()
                parsed = parse_plivo_ws_message(raw_msg)
                ev = parsed["event"]

                if ev == "start":
                    start_info: PlivoStreamStart = parsed["data"]
                    self.stream_id = start_info.stream_id or self.stream_id
                    if start_info.call_id and self.call_uuid == "unknown":
                        self.call_uuid = start_info.call_id
                        self.state.call_uuid = self.call_uuid
                    self._call_db_row = await self.repo.upsert_call(
                        {
                            "call_uuid": self.call_uuid,
                            "stream_id": self.stream_id,
                            "status": "in_progress",
                        }
                    )
                    self._response_task = asyncio.create_task(self._handle_greeting())

                elif ev == "media":
                    media: PlivoMediaPacket = parsed["data"]
                    if media.payload_bytes:
                        vad_decision = self.vad.process_mulaw_frame(
                            media.payload_bytes, is_ai_speaking=self.is_speaking
                        )
                        if vad_decision.speech_started:
                            self.last_caller_activity = time.monotonic()
                            self.silence_prompts_sent = 0
                            if self._response_task and not self._response_task.done():
                                self._schedule_playback_interrupt()
                        elif vad_decision.is_speech:
                            self.last_caller_activity = time.monotonic()

                        pcm_16k = mulaw_8k_to_pcm16_16k(media.payload_bytes)
                        self._stt_pcm_buffer.extend(pcm_16k)
                        if len(self._stt_pcm_buffer) >= 6400 or vad_decision.speech_ended:
                            chunk = bytes(self._stt_pcm_buffer)
                            self._stt_pcm_buffer.clear()
                            if chunk:
                                await self._stt_audio_queue.put(chunk)
                        if vad_decision.speech_ended and not self.is_speaking:
                            await self._commit_stt_turn()

                elif ev == "stop":
                    logger.info("Plivo stop event received for call=%s", self.call_uuid)
                    break

        except WebSocketDisconnect:
            logger.info("Plivo WebSocket disconnected for call=%s", self.call_uuid)
        except Exception as exc:
            logger.error("Plivo WebSocket error for call=%s: %s", self.call_uuid, exc)
        finally:
            await self.cleanup()

    async def cleanup(self) -> None:
        self.closed = True
        if self._pending_turn_task and not self._pending_turn_task.done():
            self._pending_turn_task.cancel()
            try:
                await self._pending_turn_task
            except asyncio.CancelledError:
                pass
        if self._response_task and not self._response_task.done():
            self._response_task.cancel()
        if self._stt_consumer_task and not self._stt_consumer_task.done():
            self._stt_consumer_task.cancel()
        if self._stt_sender_task and not self._stt_sender_task.done():
            self._stt_sender_task.cancel()
        if self._interrupt_task and not self._interrupt_task.done():
            self._interrupt_task.cancel()
        if self._watchdog_task and not self._watchdog_task.done():
            self._watchdog_task.cancel()

        background_tasks = [
            task
            for task in (
                self._response_task,
                self._stt_consumer_task,
                self._stt_sender_task,
                self._watchdog_task,
                self._interrupt_task,
            )
            if task and not task.done()
        ]
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)

        await self.stt.close()
        if self._tts_session is not None:
            await self._tts_session.close()

        duration_sec = max(1, int(time.monotonic() - self.started_at))
        avg_latency = None
        detected_lang = "en-IN"
        languages_used = ["en-IN"]
        summary = None

        if self.state:
            detected_lang = self.state.current_language
            languages_used = self.state.languages_used
            if self.state.latencies_ms:
                avg_latency = int(sum(self.state.latencies_ms) / len(self.state.latencies_ms))
            if self.state.history:
                user_turns = [m["content"] for m in self.state.history if m["role"] == "user"]
                summary = f"Handled {len(user_turns)} caller enquiries in {', '.join(languages_used)}."

        existing = await self.repo.get_call_by_uuid(self.call_uuid)
        final_status = "transferred" if (existing and existing.get("status") == "transferred") else "completed"

        await self.repo.upsert_call(
            {
                "call_uuid": self.call_uuid,
                "stream_id": self.stream_id or None,
                "status": final_status,
                "detected_language": detected_lang,
                "languages_used": languages_used,
                "ended_at": datetime.now(timezone.utc).isoformat(),
                "duration_seconds": duration_sec,
                "avg_response_latency_ms": avg_latency,
                "call_summary": summary,
            }
        )


class CallSessionManager:
    """Thread/async-safe registry tracking concurrent active calls."""

    def __init__(self):
        self._sessions: Dict[str, CallSession] = {}

    @property
    def active_count(self) -> int:
        return len(self._sessions)

    def register(self, session: CallSession) -> None:
        self._sessions[session.call_uuid] = session

    def unregister(self, call_uuid: str) -> None:
        self._sessions.pop(call_uuid, None)

    def get(self, call_uuid: str) -> Optional[CallSession]:
        return self._sessions.get(call_uuid)
