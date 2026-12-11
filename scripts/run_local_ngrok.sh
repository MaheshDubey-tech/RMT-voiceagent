#!/usr/bin/env bash
set -euo pipefail

# Local development helper launching FastAPI backend + ngrok tunnel for Plivo webhooks
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "Starting FastAPI backend on port 8000..."
cd "$ROOT_DIR/backend"
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*' &
UVICORN_PID=$!

cleanup() {
  kill "$UVICORN_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "Starting ngrok tunnel on port 8000..."
echo "Copy the https://xxxx.ngrok-free.app URL into .env as PUBLIC_BACKEND_URL and wss://xxxx.ngrok-free.app as PUBLIC_WEBSOCKET_URL,"
echo "and set Plivo Answer URL to https://xxxx.ngrok-free.app/api/plivo/answer"
ngrok http 8000
