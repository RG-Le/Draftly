# Source me: `source bench/scripts/env.sh`. Bench variables only; never sources .env.
# LLM keys/models are NOT set here; ai-engine pydantic Settings reads them from .env (cwd=ai-engine).
BENCH_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export BENCH_ROOT
export DB_HOST=127.0.0.1
export DB_PORT=55432
export DB_NAME=draftly
export DB_USER=draftly
export DB_PASSWORD=bench_pw
export DB_SSL=false
export REDIS_URL=redis://127.0.0.1:56379
export JWT_PRIVATE_KEY_PATH="$BENCH_ROOT/bench/.keys/private.pem"
export JWT_PUBLIC_KEY_PATH="$BENCH_ROOT/bench/.keys/public.pem"
export PYTHONPATH="$BENCH_ROOT/ai-engine:$BENCH_ROOT"
if [ -f "$BENCH_ROOT/bench/.keys/secret_encryption_key" ]; then
  export SECRET_ENCRYPTION_KEY="$(cat "$BENCH_ROOT/bench/.keys/secret_encryption_key")"
fi
export GOOGLE_CLIENT_ID=bench-dummy-client-id
export GOOGLE_CLIENT_SECRET=bench-dummy-client-secret
unset AI_WORKER_URL
if [ -x "$BENCH_ROOT/bench/.venv/Scripts/python.exe" ]; then
  export BENCH_PY="$BENCH_ROOT/bench/.venv/Scripts/python.exe"
else
  export BENCH_PY="$BENCH_ROOT/bench/.venv/bin/python"
fi

# Orchestrator: configured primary (gemini-2.0-flash-001) is discontinued; override for bench (env > .env)
export LLM_PRIMARY_MODEL="openai/google/gemini-2.5-flash"
export LLM_FALLBACK_MODEL="${BENCH_FALLBACK_MODEL:-openai/google/gemini-2.5-flash-lite}"
