# Architecture Documentation

## End-to-End Telephony Voice Flow

```text
Caller (PSTN / Mobile)
   │
   ▼
Plivo Voice Network
   ├── POST /api/plivo/answer (V3 Signature verified) ──▶ Returns <Stream bidirectional="true"> XML + signed WS token
   ├── POST /api/plivo/status (V3 Signature verified) ──▶ Tracks call/stream lifecycle
   ├── POST /api/plivo/hangup (V3 Signature verified) ──▶ Finalizes duration, status, hangup cause
   │
   ▼
WSS /ws/plivo (Short-lived HMAC token + optional Plivo V3 handshake check)
   │
   ▼
FastAPI CallSession (Isolated per active CallUUID)
   ├── Inbound audio: 8kHz G.711 mu-law (20ms / 160-byte Base64 frames)
   │     ├── AdaptiveEnergyVAD (<100ms barge-in detection -> cancels LLM/TTS + sends Plivo clearAudio)
   │     └── Codec converter (mu-law 8kHz -> PCM16 16kHz) -> Sarvam AI Streaming STT (saaras:v4, codemix)
   │
   ├── Turn Manager & Multilingual Agent (en-IN, hi-IN, mr-IN + Hinglish/Marathi-English code-mix)
   │     ├── Grounded RAG: Google gemini-embedding-001 (768d) -> Supabase pgvector match_knowledge_chunks
   │     ├── Courses & Approved FAQs lookup
   │     └── Google Gemini (gemini-2.5-flash) streaming with strict anti-hallucination & prompt-injection guards
   │
   └── Outbound audio: Sentence-buffered streaming -> Sarvam Bulbul TTS (bulbul:v4-flash, 8kHz mu-law)
         └── Chunked into 160-byte (20ms) frames -> Plivo playAudio JSON events
```

## Key Design Decisions

1. **Asynchronous Pipeline (`backend/app/voice/pipeline.py`)**: Implemented natively with `asyncio` tasks for deterministic Plivo `<Stream>` framing, sub-100ms local VAD barge-in cancellation, `clearAudio` flushing, and exact per-turn latency instrumentation (`avg_response_latency_ms`).
2. **Audio Codec Fidelity (`backend/app/telephony/audio_codec.py`)**: Uses an exact ITU-T G.711 mu-law lookup table and NumPy linear resampling so it runs identically across Python 3.9–3.13 without relying on the deprecated `audioop` stdlib module.
3. **Grounded RAG (`backend/app/knowledge/retriever.py`)**: Every factual response is constrained to approved `knowledge_chunks`, `courses`, `faqs`, and `colleges` records. If no source clears similarity thresholds, the agent acknowledges missing information and offers a human representative transfer.
4. **Privacy by Default**: `ENABLE_CALL_RECORDING=false` and `ENABLE_TRANSCRIPT_STORAGE=false` by default; caller numbers are masked (`+91******3210`) and hashed (`caller_hash`), and Aadhaar/password/card patterns are scrubbed before logging or storage.
