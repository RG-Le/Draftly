#!/usr/bin/env bash
# Start the REAL gateway (HTTP + BullMQ workers, all in one process) against the bench stack,
# with googleapis redirected to the Gmail mock and all non-loopback egress blocked.
#   Terminal 1: node bench/gateway/gmail-mock.mjs
#   Terminal 2: bench/gateway/start-gateway.sh
# Overridable env: GMAIL_MOCK_URL, API_PORT, LOG_LEVEL (default warn), RATE_LIMIT_USER_PER_MIN, RATE_LIMIT_IP_PER_MIN.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/bench/scripts/env.sh"

# Gateway uses its OWN database; never `draftly` (the triage eval truncates that one).
export DB_NAME=draftly_gw
export NODE_ENV=production
export API_PORT="${API_PORT:-3000}"
export LOG_LEVEL="${LOG_LEVEL:-warn}"
export GMAIL_MOCK_URL="${GMAIL_MOCK_URL:-http://127.0.0.1:4010}"
# Dummy Google creds (dotenv does not override already-exported vars, so ../.env cannot win)
export GOOGLE_CLIENT_ID=bench-dummy-client-id
export GOOGLE_CLIENT_SECRET=bench-dummy-client-secret
# Explicitly empty (not merely unset) so a value in ../.env can never be picked up: no AI worker wake-up pings.
export AI_WORKER_URL=
export GEMINI_API_KEY=
export OPENROUTER_API_KEY=
export CORS_ORIGINS=http://localhost:3001

[ -f "$ROOT/bench/.keys/secret_encryption_key" ] || { echo "run bench/scripts/setup.sh first (missing keys)"; exit 1; }
curl -fsS "$GMAIL_MOCK_URL/__health" >/dev/null || { echo "Gmail mock not reachable at $GMAIL_MOCK_URL; start it first"; exit 1; }

cd "$ROOT/gateway"
PRELOAD="$(node -e "console.log(require('url').pathToFileURL(process.argv[1]).href)" "$ROOT/bench/gateway/preload-gmail-mock.mjs")"
exec npx tsx --import "$PRELOAD" src/index.ts
