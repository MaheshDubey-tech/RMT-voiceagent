# Deployment, Operating Cost Estimates & Troubleshooting

## 1. Supabase Setup & Migrations

1. Create a new Supabase project (choose **Mumbai `ap-south-1`** for lowest latency in India).
2. Open **SQL Editor** in Supabase Dashboard and execute the three migration files in order:
   1. `supabase/migrations/001_initial_schema.sql`
   2. `supabase/migrations/002_rls_and_functions.sql`
   3. `supabase/migrations/003_seed_sample_college.sql` (sample data; replace via Admin Dashboard when ready)
3. Copy from **Project Settings -> API**:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY` (backend only — never put in frontend env)
4. Create an admin user in **Authentication -> Users**, then insert their `auth.users.id` into `public.admin_users` with `role = 'super_admin'` and `is_active = true`.
5. Run `python scripts/seed_kb.py` once from `college-voice-agent/` to embed and index the sample knowledge base documents into `knowledge_chunks`.

## 2. Local Development with Docker / venv & ngrok

1. Copy `.env.example` to `.env` and populate API credentials.
2. Start backend + ngrok:
   ```bash
   ./scripts/run_local_ngrok.sh
   ```
3. Copy the printed `https://xxxx.ngrok-free.app` URL into `.env`:
   - `PUBLIC_BACKEND_URL=https://xxxx.ngrok-free.app`
   - `PUBLIC_WEBSOCKET_URL=wss://xxxx.ngrok-free.app`
4. Update your Plivo Application **Answer URL** and **Hangup URL** to point to that ngrok URL, then restart the backend so it picks up the updated `.env`.
5. Start the Next.js admin dashboard:
   ```bash
   cd frontend && npm run dev
   ```
   Or run both services via Docker:
   ```bash
   docker compose up --build
   ```

## 3. Production Deployment

### Backend (Railway or Render)
- **Railway**: Point service root to `college-voice-agent/backend` (uses `backend/Dockerfile` and `backend/railway.json`). Set all `.env` variables in Railway Variables, including `PUBLIC_BACKEND_URL=https://<your-app>.up.railway.app` and `PUBLIC_WEBSOCKET_URL=wss://<your-app>.up.railway.app`.
- **Render**: Use the root `render.yaml` blueprint and configure the synced secrets in the Render dashboard.
- Verify health check: `GET https://<your-backend>/health`.

### Frontend (Vercel)
- Import repository in Vercel with Root Directory set to `college-voice-agent/frontend`.
- Set environment variables:
  - `NEXT_PUBLIC_API_URL=https://<your-backend-url>`
  - `NEXT_PUBLIC_SUPABASE_URL=<your-supabase-url>`
  - `NEXT_PUBLIC_SUPABASE_ANON_KEY=<your-supabase-anon-key>`
- Deploy and set `ALLOWED_ORIGINS=https://<your-vercel-app>.vercel.app` on the backend.

## 4. Verified Operating Cost Estimates (Pay-As-You-Go)

Based on current official provider pricing verified during implementation:

| Component | Verified Rate | Est. Cost per 3-Min Call |
| :--- | :--- | :--- |
| **Plivo India Domestic Voice** | ~₹0.38 / minute | ~₹1.14 |
| **Sarvam AI Streaming STT (`saaras:v4`)** | ~₹0.49 / minute (pay-as-you-go) | ~₹1.47 |
| **Sarvam AI Bulbul TTS (`bulbul:v4-flash`)** | ₹20 / 10,000 chars (~₹0.002/char; ~1,200 chars per 3-min call) | ~₹2.40 |
| **Google Gemini (`gemini-2.5-flash`)** | $0.30 / 1M input tokens, $2.50 / 1M output tokens (~12k in + 1.5k out per call) | ~$0.0074 (~₹0.63) |
| **Supabase / Vercel / Railway** | Free tiers for dev; ~$20–$45/mo combined on Pro/Starter tiers | Fixed monthly infra |
| **Total Variable Cost (per 3-min call)** | | **~₹5.60 – ₹6.00 (~$0.07) per call** |

*(Actual charges depend on carrier pulse increments, call duration, response verbosity, and currency exchange rates.)*

## 5. Troubleshooting

- **`403 Invalid Plivo V3 webhook signature`**: Ensure `PUBLIC_BACKEND_URL` matches the exact HTTPS domain configured in Plivo Console and `--proxy-headers --forwarded-allow-ips '*'` is passed to Uvicorn so `X-Forwarded-Proto`/`Host` match.
- **`WebSocket closed with 1008`**: Check that `PUBLIC_WEBSOCKET_URL` starts with `wss://` (not `https://`), `WEBSOCKET_SIGNING_SECRET` is identical across workers, and ngrok tunnel is active.
- **`4590 violates_media_anchoring` on Indian Plivo numbers**: Your backend or SIP/media termination is outside India; deploy backend in an India region (`ap-south-1` / `asia-south1`) or contact Plivo India support.
- **No grounded answers in RAG**: Verify documents show `status=indexed`, `is_approved=true`, `is_active=true` in the Knowledge Base tab, and `match_knowledge_chunks` RPC exists in Supabase.
