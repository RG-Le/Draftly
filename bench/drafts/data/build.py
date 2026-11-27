#!/usr/bin/env python3
"""Compile the hand-authored sources in author/ into the frozen dataset files and write MANIFEST.json.

    python bench/drafts/data/build.py            # writes personas.json, samples.jsonl, threads.jsonl, MANIFEST.json

Only mechanical work happens here (timestamps, addressing, validation, hashing). All text is authored by hand.
After MANIFEST.json is written the data is FROZEN: run_draft_eval.py verifies the hashes before every run.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "author"))

from personas import PERSONAS  # noqa: E402
import threads_founder, threads_engmgr, threads_designer, threads_gradstudent  # noqa: E402

THREAD_SETS = {
    "pers_founder": threads_founder.THREADS,
    "pers_engmgr": threads_engmgr.THREADS,
    "pers_designer": threads_designer.THREADS,
    "pers_gradstudent": threads_gradstudent.THREADS,
}
FROZEN = ("personas.json", "samples.jsonl", "threads.jsonl")


def addr(s: str) -> str:
    return s.split("<")[-1].rstrip(">").strip() if "<" in s else s.strip()


def words(s: str) -> int:
    return len(s.split())


def build():
    personas_out, samples_out, threads_out = [], [], []
    for pid, p in PERSONAS.items():
        assert len(p["samples"]) == 8, pid
        wc = sorted(words(b) for _, _, b in p["samples"])
        median = (wc[3] + wc[4]) / 2
        personas_out.append({
            "id": pid, "name": p["name"], "first": p["first"], "last": p["last"], "email": p["email"],
            "role": p["role"], "style_notes": p["style_notes"], "greeting_re": p["greeting_re"],
            "signoff_re": p["signoff_re"], "signoff_label": p["signoff_label"],
            "sample_word_counts": [words(b) for _, _, b in p["samples"]], "sample_median_words": median})
        base = datetime(2026, 10, 2, 9, 0, tzinfo=timezone.utc)
        for i, (to, subj, body) in enumerate(p["samples"]):
            samples_out.append({"persona_id": pid, "idx": i, "to": to, "subject": subj, "body_text": body,
                                "sent_at": (base + timedelta(days=3 * i)).isoformat()})
        for t in THREAD_SETS[pid]:
            end = datetime.strptime(t["date"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            k = len(t["msgs"])
            counterpart = next(addr(m[1]) for m in reversed(t["msgs"]) if m[0] == "in")
            msgs = []
            for j, m in enumerate(t["msgs"]):
                ts = end - timedelta(days=(k - 1 - j), hours=(k - 1 - j) * 2)
                subj = t["subject"]
                if m[0] == "in":
                    msgs.append({"from": m[1], "to": [p["email"]], "cc": [], "subject": subj, "body_text": m[2],
                                 "received_at": ts.isoformat(), "is_sent_by_user": False, "is_draft": False})
                else:
                    msgs.append({"from": f'{p["name"]} <{p["email"]}>', "to": [counterpart], "cc": [], "subject": subj,
                                 "body_text": m[1], "received_at": ts.isoformat(), "is_sent_by_user": True,
                                 "is_draft": False})
            assert msgs[-1]["is_sent_by_user"] is False, t["id"]
            threads_out.append({
                "id": t["id"], "persona_id": pid, "subject": t["subject"], "messages": msgs,
                "sender_tokens": t["sender"],
                "has_prior_user_message": any(m["is_sent_by_user"] for m in msgs),
                "facts": [{"id": f"f{n+1}", "text": x} for n, x in enumerate(t["facts"])],
                "unknowns": [{"id": f"u{n+1}", "text": x} for n, x in enumerate(t["unknowns"])]})
    # validation
    ids = [t["id"] for t in threads_out]
    assert len(ids) == len(set(ids)) == 48, len(ids)
    for pid in PERSONAS:
        assert sum(t["persona_id"] == pid for t in threads_out) == 12, pid
    assert len({t["subject"] for t in threads_out}) == 48, "duplicate thread subjects"
    for t in threads_out:
        assert t["facts"], t["id"]
        body = t["messages"][-1]["body_text"]
        assert not re.search(r"\[[A-Za-z ]+\]", body), t["id"]
    return personas_out, samples_out, threads_out


def write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    personas, samples, threads = build()
    (HERE / "personas.json").write_text(
        json.dumps({"personas": personas}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_jsonl(HERE / "samples.jsonl", samples)
    write_jsonl(HERE / "threads.jsonl", threads)
    n_facts = sum(len(t["facts"]) for t in threads)
    n_unk = sum(len(t["unknowns"]) for t in threads)
    manifest = {
        "frozen_at": datetime.now().replace(microsecond=0).isoformat(),
        "frozen_before_any_eval": True,
        "files": {f: sha256(HERE / f) for f in FROZEN},
        "n_personas": len(personas), "n_samples": len(samples), "n_threads": len(threads),
        "n_facts": n_facts, "n_unknowns": n_unk,
        "n_threads_with_prior_user_message": sum(t["has_prior_user_message"] for t in threads),
        "sample_median_words": {p["id"]: p["sample_median_words"] for p in personas},
        "note": "Hand-authored synthetic data; all people/companies are fictional (.example domains).",
    }
    (HERE / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
