# Rainbow Media Tech AI Voice Agent (Plivo + Sarvam AI + Gemini + Supabase)

A multilingual company voice agent that answers live telephone calls over **Plivo Bidirectional Audio Streaming**, transcribes Indian English, Hindi, Marathi, and code-mixed speech with **Sarvam AI (`saaras:v4`)**, retrieves grounded company service information from **Supabase pgvector**, generates concise streamed responses with hosted **Gemini 3.1 Flash-Lite**, and streams natural Indian-accented audio back with **Sarvam Bulbul (`bulbul:v4-flash`)**.

## Repository Structure

```text
college-voice-agent/
├── frontend/               # Next.js, TypeScript, Tailwind CSS, shadcn-style Admin Dashboard
├── backend/                # FastAPI backend, Plivo telephony, Sarvam STT/TTS, Gemini & RAG
│   ├── app/
│   │   ├── api/            # /api/plivo/*, /ws/plivo, /api/admin/*, /health
│   │   ├── telephony/      # Plivo XML, REST client, WS protocol, G.711 mu-law <-> PCM16 codec
│   │   ├── voice/          # Adaptive VAD + asynchronous bidirectional CallSession pipeline
│   │   ├── services/       # Sarvam STT/TTS, Gemini LLM + mock providers
│   │   ├── knowledge/      # PDF/CSV/TXT/URL extractors, chunker, Gemini embeddings, RAG retriever
│   │   ├── agents/         # Multilingual detection, system prompt, stateful RainbowMediaTechAgent
│   │   ├── database/       # Supabase PostgreSQL + pgvector repo & offline test repo
│   │   ├── security/       # Plivo V3 signature validation, WS tokens, RBAC, PII masking, rate limit
│   │   └── main.py
│   ├── tests/              # Automated pytest suite (mock providers; zero paid API credits)
│   ├── requirements.txt
│   └── Dockerfile
├── supabase/migrations/    # PostgreSQL + pgvector schema, RLS policies, RPCs, sample seed
├── knowledge-base/         # Rainbow Media Tech services, FAQ, and lead qualification knowledge base
├── scripts/                # KB indexing script & local ngrok runner
├── docs/                   # Architecture, Plivo India compliance, deployment & cost guide
├── docker-compose.yml
└── .env.example
```

## Quick Start

1. **Configure Environment**: Copy `.env.example` to `.env` and fill in Plivo, Sarvam AI, and Gemini API credentials. The voice agent uses the hosted Gemini 3.1 Flash-Lite API; no local model installation is needed.
2. **Run Supabase Migrations**: Execute migrations `001` through `005` in order in the Supabase SQL Editor. Migration `005_rainbow_media_tech.sql` converts the bundled demo tenant to RMT and deactivates its sample clinic FAQs.
3. **Run Backend Tests (Mock Mode)**:
   ```bash
   cd backend
   .venv/bin/pytest -v
   ```
4. **Run Backend + ngrok for Live Plivo Calls**:
   ```bash
   ./scripts/run_local_ngrok.sh
   ```
5. **Run Admin Dashboard**:
   ```bash
   cd frontend
   npm run dev
   ```

See [docs/architecture.md](docs/architecture.md), [docs/plivo_india_setup.md](docs/plivo_india_setup.md), and [docs/deployment_and_costs.md](docs/deployment_and_costs.md) for full production instructions.

## Hosted free-tier deployment

The root `render.yaml` prepares the FastAPI voice backend as a free Render web service. Connect this repository in Render, create the Blueprint, then enter the Plivo, Sarvam, Gemini, database, and public service URL values in its environment settings. Set the Plivo answer URL to the deployed `/api/plivo/answer` endpoint. The Render free instance can sleep after inactivity, so wake it and place a test call before a live demonstration.
