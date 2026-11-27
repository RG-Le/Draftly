#!/usr/bin/env bash
# Bring up the bench stack, venv, schema (real knex migrations) and JWT/encryption keys.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
# 1. venv (host Python 3.12)
if [ ! -d bench/.venv ]; then
  (py -3.12 -m venv bench/.venv 2>/dev/null || python -m venv bench/.venv)
fi
PY=bench/.venv/Scripts/python.exe; [ -x "$PY" ] || PY=bench/.venv/bin/python
"$PY" -m pip install -q -r bench/requirements.txt
# 2. keys
mkdir -p bench/.keys
if [ ! -f bench/.keys/private.pem ]; then
  node -e "
const {generateKeyPairSync}=require('node:crypto');const fs=require('node:fs');
const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048,publicKeyEncoding:{type:'spki',format:'pem'},privateKeyEncoding:{type:'pkcs8',format:'pem'}});
fs.writeFileSync('bench/.keys/private.pem',privateKey);fs.writeFileSync('bench/.keys/public.pem',publicKey);
fs.writeFileSync('bench/.keys/secret_encryption_key',require('node:crypto').randomBytes(32).toString('hex'));"
fi
# 3. stack
docker compose -f bench/docker-compose.bench.yml up -d --wait
# 4. schema
source bench/scripts/env.sh
[ -d gateway/node_modules ] || (cd gateway && npm ci)
(cd gateway && npx tsx ../bench/gateway/migrate.mjs)
echo "tables: $(docker exec draftly-bench-postgres psql -U draftly -d draftly -tAc "select count(*) from information_schema.tables where table_schema='public'")"
