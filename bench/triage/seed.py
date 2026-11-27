"""Seed the bench Postgres (database `draftly`) from a dataset JSONL.

Uses raw SQL against the schema created by the real knex migrations (no create_all).
Deterministic UUIDs (uuid5) so thread ids are stable across invocations and resumes.

Safety: refuses to run unless DB_NAME == "draftly" on the bench host/port, because it TRUNCATEs.
(Other workers use `draftly_gw`; never point this at it.)
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

NS = uuid.UUID("6f1c6a52-7c0e-4b1d-9d63-0b3f2d3b6a11")
BENCH_PERSONAS = Path(__file__).resolve().parents[1] / "data" / "personas.json"
ALLOWED_DB = "draftly"


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_dataset(path: str | Path, limit: int | None = None) -> list[dict]:
    recs = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs[:limit] if limit else recs


def load_personas() -> dict[str, dict]:
    data = json.loads(BENCH_PERSONAS.read_text(encoding="utf-8"))
    return {p["id"]: p for p in data["personas"]}


def user_uuid(persona_id: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"user:{persona_id}")


def thread_uuid(rec_id: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"thread:{rec_id}")


def _addr(s: str) -> str:
    return s.split("<")[-1].rstrip(">").strip() if "<" in s else s.strip()


async def seed(records: list[dict]) -> dict:
    """TRUNCATE the triage-related tables and insert users/connections/threads/messages for `records`.

    Returns {"users": n, "threads": n, "messages": n, "thread_ids": {rec_id: uuid_str},
             "user_ids": {persona_id: uuid_str}}.
    """
    from src.config.settings import get_settings
    from src.config.database import get_engine

    st = get_settings()
    if st.db_name != ALLOWED_DB or st.db_port != 55432 or st.db_host not in ("127.0.0.1", "localhost"):
        raise RuntimeError(
            f"seed refuses to TRUNCATE {st.db_host}:{st.db_port}/{st.db_name}; "
            f"expected bench Postgres 127.0.0.1:55432/{ALLOWED_DB} (source bench/scripts/env.sh)")

    personas = load_personas()
    used = sorted({r["persona_id"] for r in records})
    missing = [p for p in used if p not in personas]
    if missing:
        raise ValueError(f"unknown persona ids in dataset: {missing}")

    engine = get_engine()
    n_msgs = 0
    thread_ids: dict[str, str] = {}
    user_ids: dict[str, str] = {}
    async with engine.begin() as conn:
        # CASCADE also clears drafts/user_preferences etc. so the DB is purely this dataset.
        await conn.execute(text(
            "TRUNCATE TABLE triage_results, email_messages, email_threads, user_connections, users CASCADE"))

        conn_ids: dict[str, uuid.UUID] = {}
        for pid in used:
            p = personas[pid]
            uid = user_uuid(pid)
            cid = uuid.uuid5(NS, f"conn:{pid}")
            user_ids[pid] = str(uid)
            conn_ids[pid] = cid
            await conn.execute(text(
                "INSERT INTO users (id, email, name, role, is_active) VALUES (:id, :email, :name, 'user', true)"),
                {"id": uid, "email": p["email"].lower(), "name": p["name"]})
            await conn.execute(text(
                "INSERT INTO user_connections (id, user_id, connector_type, encrypted_access_token, "
                "encrypted_refresh_token, token_expires_at, status, connector_metadata) "
                "VALUES (:id, :uid, 'gmail', :a, :r, now() + interval '1 day', 'active', CAST(:meta AS jsonb))"),
                {"id": cid, "uid": uid, "a": b"bench-dummy-access", "r": b"bench-dummy-refresh",
                 "meta": json.dumps({"email": p["email"].lower()})})

        for rec in records:
            tid = thread_uuid(rec["id"])
            thread_ids[rec["id"]] = str(tid)
            msgs = rec["messages"]
            times = [datetime.fromisoformat(m["received_at"]) for m in msgs]
            participants = sorted({_addr(m["from"]) for m in msgs} | {a for m in msgs for a in m["to"]})
            await conn.execute(text(
                "INSERT INTO email_threads (id, connection_id, external_thread_id, subject, participants, "
                "message_count, last_message_at, sync_status) "
                "VALUES (:id, :cid, :ext, :subj, CAST(:parts AS jsonb), :n, :last, 'synced')"),
                {"id": tid, "cid": conn_ids[rec["persona_id"]], "ext": f"bench-{rec['id']}",
                 "subj": msgs[0]["subject"], "parts": json.dumps(participants), "n": len(msgs),
                 "last": max(times)})
            for i, (m, ts) in enumerate(zip(msgs, times)):
                await conn.execute(text(
                    "INSERT INTO email_messages (id, thread_id, external_message_id, from_address, "
                    "to_addresses, cc_addresses, subject, body_text, received_at, is_sent_by_user, is_draft) "
                    "VALUES (:id, :tid, :ext, :frm, CAST(:to AS jsonb), CAST(:cc AS jsonb), :subj, :body, "
                    ":ts, :sent, :draft)"),
                    {"id": uuid.uuid5(NS, f"msg:{rec['id']}:{i}"), "tid": tid, "ext": f"bench-{rec['id']}-m{i}",
                     "frm": m["from"], "to": json.dumps(m["to"]), "cc": json.dumps(m["cc"]),
                     "subj": m["subject"], "body": m["body_text"], "ts": ts,
                     "sent": bool(m["is_sent_by_user"]), "draft": bool(m["is_draft"])})
                n_msgs += 1

    return {"users": len(used), "threads": len(records), "messages": n_msgs,
            "thread_ids": thread_ids, "user_ids": user_ids}


if __name__ == "__main__":      # python bench/triage/seed.py <dataset.jsonl>   (cwd=ai-engine, env.sh sourced)
    import asyncio
    import sys

    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT / "ai-engine"), str(ROOT)]
    from src.config.database import dispose_engine

    async def _main(path):
        out = await seed(load_dataset(path))
        await dispose_engine()
        print({k: v for k, v in out.items() if k in ("users", "threads", "messages")})

    asyncio.run(_main(sys.argv[1]))
