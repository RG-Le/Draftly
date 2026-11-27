"""Seed the bench Postgres (database `draftly`) for the draft-quality eval.

Two phases, so the profile pipeline only ever sees the 8 style samples per persona:
  seed_styles()   : TRUNCATE, then users + gmail connections + one thread/message per sent-email sample.
  seed_threads()  : add the 48 eval threads (incoming messages and any earlier replies by the user).
Same safety rule as bench/triage/seed.py: refuses to TRUNCATE anything except bench Postgres 127.0.0.1:55432/draftly.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

NS = uuid.UUID("5b0f2a44-91c3-4d7e-8f10-2c6a7d1e9b33")
DATA = Path(__file__).resolve().parent / "data"
ALLOWED_DB = "draftly"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_dataset() -> dict:
    personas = {p["id"]: p for p in json.loads((DATA / "personas.json").read_text(encoding="utf-8"))["personas"]}
    return {"personas": personas, "samples": read_jsonl(DATA / "samples.jsonl"),
            "threads": read_jsonl(DATA / "threads.jsonl")}


def user_uuid(pid: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"user:{pid}")


def thread_uuid(tid: str) -> uuid.UUID:
    return uuid.uuid5(NS, f"thread:{tid}")


def _check_db():
    from src.config.settings import get_settings
    st = get_settings()
    if st.db_name != ALLOWED_DB or st.db_port != 55432 or st.db_host not in ("127.0.0.1", "localhost"):
        raise RuntimeError(f"refusing to TRUNCATE {st.db_host}:{st.db_port}/{st.db_name}; expected bench Postgres "
                           f"127.0.0.1:55432/{ALLOWED_DB} (source bench/scripts/env.sh)")


def _addr(s: str) -> str:
    return s.split("<")[-1].rstrip(">").strip() if "<" in s else s.strip()


async def seed_styles(ds: dict) -> dict:
    from src.config.database import get_engine
    _check_db()
    engine = get_engine()
    conn_ids = {}
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE triage_results, drafts, user_profiles, email_messages, email_threads, "
                                "user_connections, users CASCADE"))
        for pid, p in ds["personas"].items():
            uid, cid = user_uuid(pid), uuid.uuid5(NS, f"conn:{pid}")
            conn_ids[pid] = cid
            await conn.execute(text("INSERT INTO users (id, email, name, role, is_active) "
                                    "VALUES (:id, :email, :name, 'user', true)"),
                               {"id": uid, "email": p["email"].lower(), "name": p["name"]})
            await conn.execute(text(
                "INSERT INTO user_connections (id, user_id, connector_type, encrypted_access_token, "
                "encrypted_refresh_token, token_expires_at, status, connector_metadata) "
                "VALUES (:id, :uid, 'gmail', :a, :r, now() + interval '1 day', 'active', CAST(:meta AS jsonb))"),
                {"id": cid, "uid": uid, "a": b"bench-dummy-access", "r": b"bench-dummy-refresh",
                 "meta": json.dumps({"email": p["email"].lower()})})
        for s in ds["samples"]:
            pid, ts = s["persona_id"], datetime.fromisoformat(s["sent_at"])
            p = ds["personas"][pid]
            tid = uuid.uuid5(NS, f"sample-thread:{pid}:{s['idx']}")
            await conn.execute(text(
                "INSERT INTO email_threads (id, connection_id, external_thread_id, subject, participants, "
                "message_count, last_message_at, sync_status) VALUES (:id, :cid, :ext, :subj, CAST(:parts AS jsonb), 1, "
                ":last, 'synced')"),
                {"id": tid, "cid": conn_ids[pid], "ext": f"bench-sample-{pid}-{s['idx']}", "subj": s["subject"],
                 "parts": json.dumps(sorted({p["email"], _addr(s["to"])})), "last": ts})
            await conn.execute(text(
                "INSERT INTO email_messages (id, thread_id, external_message_id, from_address, to_addresses, "
                "cc_addresses, subject, body_text, received_at, is_sent_by_user, is_draft) VALUES (:id, :tid, :ext, "
                ":frm, CAST(:to AS jsonb), CAST('[]' AS jsonb), :subj, :body, :ts, true, false)"),
                {"id": uuid.uuid5(NS, f"sample-msg:{pid}:{s['idx']}"), "tid": tid,
                 "ext": f"bench-sample-{pid}-{s['idx']}-m0", "frm": f'{p["name"]} <{p["email"]}>',
                 "to": json.dumps([_addr(s["to"])]), "subj": s["subject"], "body": s["body_text"], "ts": ts})
    return {"user_ids": {pid: str(user_uuid(pid)) for pid in ds["personas"]}, "conn_ids": {k: str(v) for k, v in conn_ids.items()}}


async def seed_threads(ds: dict, conn_ids: dict) -> dict:
    from src.config.database import get_engine
    _check_db()
    engine = get_engine()
    thread_ids, n_msgs = {}, 0
    async with engine.begin() as conn:
        for rec in ds["threads"]:
            tid = thread_uuid(rec["id"])
            thread_ids[rec["id"]] = str(tid)
            msgs = rec["messages"]
            times = [datetime.fromisoformat(m["received_at"]) for m in msgs]
            parts = sorted({_addr(m["from"]) for m in msgs} | {a for m in msgs for a in m["to"]})
            await conn.execute(text(
                "INSERT INTO email_threads (id, connection_id, external_thread_id, subject, participants, "
                "message_count, last_message_at, sync_status) VALUES (:id, :cid, :ext, :subj, CAST(:parts AS jsonb), "
                ":n, :last, 'synced')"),
                {"id": tid, "cid": uuid.UUID(conn_ids[rec["persona_id"]]), "ext": f"bench-{rec['id']}",
                 "subj": rec["subject"], "parts": json.dumps(parts), "n": len(msgs), "last": max(times)})
            for i, (m, ts) in enumerate(zip(msgs, times)):
                await conn.execute(text(
                    "INSERT INTO email_messages (id, thread_id, external_message_id, from_address, to_addresses, "
                    "cc_addresses, subject, body_text, received_at, is_sent_by_user, is_draft) VALUES (:id, :tid, :ext, "
                    ":frm, CAST(:to AS jsonb), CAST(:cc AS jsonb), :subj, :body, :ts, :sent, :draft)"),
                    {"id": uuid.uuid5(NS, f"msg:{rec['id']}:{i}"), "tid": tid, "ext": f"bench-{rec['id']}-m{i}",
                     "frm": m["from"], "to": json.dumps(m["to"]), "cc": json.dumps(m["cc"]), "subj": m["subject"],
                     "body": m["body_text"], "ts": ts, "sent": bool(m["is_sent_by_user"]),
                     "draft": bool(m["is_draft"])})
                n_msgs += 1
    return {"thread_ids": thread_ids, "messages": n_msgs}
