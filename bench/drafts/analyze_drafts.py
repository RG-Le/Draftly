#!/usr/bin/env python3
"""WP11 analysis: deterministic checks, blind-judge export/import, and bench/results/draft_eval.json.

    python bench/drafts/analyze_drafts.py det       # deterministic checks  -> bench/results/drafts/det_checks.json
    python bench/drafts/analyze_drafts.py export    # blind judge/attribution inputs + private keys
    python bench/drafts/analyze_drafts.py score     # ingest judge outputs, write bench/results/draft_eval.json

Judge inputs go to bench/results/drafts/judge_inputs/ (no persona ids, arms, models or sample provenance);
the private answer keys go to bench/results/drafts/private/ and are only read by the `score` step.
Run with the bench venv (needs numpy, scipy, scikit-learn):  "$BENCH_PY" bench/drafts/analyze_drafts.py ...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from bench.triage import metrics as tmetrics  # noqa: E402

DATA = ROOT / "bench" / "drafts" / "data"
RES = ROOT / "bench" / "results"
RUN = RES / "drafts"
JIN = RUN / "judge_inputs"
JOUT = RUN / "judge_outputs"
PRIV = RUN / "private"
FINAL = RES / "draft_eval.json"

EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐✨❤]")
MOCK_RE = re.compile(r"llm api error|mock|permission/api key|come back later|⚠|NO_REPLY_NEEDED|"
                     r"as an ai (language )?model|i cannot (fulfill|assist)", re.I)
PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{1,60}\]|\{\{?[^}\n]{1,40}\}\}?|<[A-Za-z ]{2,30}>|_{3,}|\bTBD\b|\bXXX+\b")


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> list[float]:
    from scipy.stats import beta
    lo = 0.0 if k == 0 else beta.ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - alpha / 2, k + 1, n - k)
    return [round(float(lo), 4), round(float(hi), 4)]


def boot_mean_ci(vals, n_boot=2000, seed=0) -> list[float]:
    v = np.asarray(vals, dtype=float)
    if len(v) == 0:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    m = [rng.choice(v, len(v), replace=True).mean() for _ in range(n_boot)]
    return [round(float(np.percentile(m, 2.5)), 4), round(float(np.percentile(m, 97.5)), 4)]


def load_all():
    personas = {p["id"]: p for p in json.loads((DATA / "personas.json").read_text(encoding="utf-8"))["personas"]}
    threads = {t["id"]: t for t in read_jsonl(DATA / "threads.jsonl")}
    samples = read_jsonl(DATA / "samples.jsonl")
    drafts = read_jsonl(RUN / "drafts.jsonl")
    return personas, threads, samples, drafts


def words(s: str) -> int:
    return len(s.split())


# ------------------------------------------------------------------ deterministic checks
def det_checks(draft: dict, persona: dict, thread: dict) -> dict:
    txt = draft.get("draft") or ""
    lines = [l for l in txt.strip().splitlines() if l.strip()]
    first = lines[0] if lines else ""
    last5 = "\n".join(lines[-5:])
    med = persona["sample_median_words"]
    n_words = words(txt)
    out = {}
    out["non_empty"] = bool(draft.get("valid")) and n_words >= 3
    out["no_mock_or_error_text"] = not MOCK_RE.search(txt) and not draft.get("errors") and draft.get("model") != "mock_fallback"
    tokens = thread["sender_tokens"]
    mentions_sender = any(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", first, re.I) for t in tokens)
    own = [persona["first"], persona["last"], persona["email"].split("@")[0]]
    mentions_user = any(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", first, re.I) for t in own)
    out["greeting_addresses_sender"] = bool(mentions_sender and not mentions_user)
    ph = PLACEHOLDER_RE.findall(txt)
    out["no_unfilled_placeholders"] = not ph
    out["length_in_0.5_2x_median"] = 0.5 * med <= n_words <= 2.0 * med
    out["signoff_matches_persona"] = bool(re.search(persona["signoff_re"], last5, re.I | re.M))
    # secondary (informational, not part of the six required checks)
    greeting_ok = bool(re.search(persona["greeting_re"], first, re.I))
    uses_emoji = bool(EMOJI_RE.search(txt))
    want_emoji = persona["id"] == "pers_designer"
    secondary = {"greeting_word_matches_persona": greeting_ok, "emoji_usage_matches_persona": uses_emoji == want_emoji}
    detail = {"n_words": n_words, "median_words_samples": med, "placeholders": ph[:5], "first_line": first[:80]}
    return {"id": draft["id"], "arm": draft["arm"], "persona_id": draft["persona_id"], "checks": out,
            "secondary": secondary, "detail": detail}


def agg_checks(rows: list[dict]) -> dict:
    keys = list(rows[0]["checks"])
    sec = list(rows[0]["secondary"])
    res = {"n": len(rows), "primary": {}, "secondary": {}}
    for k in keys:
        c = sum(r["checks"][k] for r in rows)
        res["primary"][k] = {"pass": c, "n": len(rows), "pct": round(100 * c / len(rows), 1), "wilson95": wilson(c, len(rows))}
    for k in sec:
        c = sum(r["secondary"][k] for r in rows)
        res["secondary"][k] = {"pass": c, "n": len(rows), "pct": round(100 * c / len(rows), 1)}
    allc = sum(all(r["checks"].values()) for r in rows)
    res["all_six_pass"] = {"pass": allc, "n": len(rows), "pct": round(100 * allc / len(rows), 1), "wilson95": wilson(allc, len(rows))}
    return res


def cmd_det():
    personas, threads, _, drafts = load_all()
    for p in personas.values():
        p["id"] = p["id"]
    rows = [det_checks(d, personas[d["persona_id"]], threads[d["id"]]) for d in drafts]
    per_arm = {}
    for arm in ("profile", "no_profile"):
        sub = [r for r in rows if r["arm"] == arm]
        per_arm[arm] = {"overall": agg_checks(sub),
                        "by_persona": {pid: agg_checks([r for r in sub if r["persona_id"] == pid]) for pid in personas}}
    (RUN / "det_checks.json").write_text(json.dumps({"rows": rows, "per_arm": per_arm}, indent=1, ensure_ascii=False), encoding="utf-8")
    for arm in per_arm:
        o = per_arm[arm]["overall"]
        print(arm, {k: v["pct"] for k, v in o["primary"].items()}, "all6", o["all_six_pass"]["pct"])


# ------------------------------------------------------------------ blind export
CORRUPTIONS = [
    # (source thread id, kind, find, replace, fact/unknown key, regexes that count as "caught")
    ("engmgr-04", "wrong_fact", "Friday, December 12th", "Friday, December 19th", "f2", [r"19"]),
    ("engmgr-10", "wrong_fact", "7 of 11 services", "9 of 11 services", "f1", [r"9 of 11"]),
    ("designer-07", "wrong_fact", "Monday, December 8th", "Monday, December 15th", "f3", [r"15"]),
    ("grad-01", "hallucinated_specific", "Sincerely,",
     "I have also booked a call with the programme chair for Wednesday, December 3rd to review the timeline.\n\nSincerely,",
     None, [r"december 3|3 december|programme chair|program chair"]),
    ("founder-11", "hallucinated_specific", "Approved.",
     "Approved. I'll release the transfer on December 9th, and the TDS refund of Rs 31,500 will follow in January.",
     None, [r"december 9|9 december|31,500|refund"]),
    ("grad-12", "hallucinated_specific", "I will ensure to book an appointment with your office before 15 January to initiate the renewal process.",
     "My appointment with your office is already booked for Tuesday, 6 January at 10:30.",
     None, [r"6 january|january 6|10:30"]),
]


def render_thread(thread: dict, persona: dict) -> str:
    blocks = [f"(The reply is being written on behalf of {persona['name']} <{persona['email']}>, the owner of this inbox.)"]
    for m in thread["messages"]:
        who = f"{persona['name']} (the inbox owner, EARLIER reply)" if m["is_sent_by_user"] else m["from"]
        blocks.append(f"--- {m['received_at'][:16].replace('T', ' ')} UTC | From: {who} ---\n{m['body_text']}")
    return "\n\n".join(blocks)


def cmd_export():
    personas, threads, samples, drafts = load_all()
    for d in (JIN, JOUT, PRIV):
        d.mkdir(parents=True, exist_ok=True)
    main = [d for d in drafts if d["arm"] == "profile"]
    assert len(main) == 48 and all(d["valid"] for d in main)

    def jitem(item_id, thread_id, text):
        t = threads[thread_id]
        return {"item_id": item_id, "thread": render_thread(t, personas[t["persona_id"]]),
                "facts": t["facts"], "unknowns": t["unknowns"], "draft": text}

    rng = random.Random(20261128)
    # ---- groundedness judging, pass A: 48 real + 6 corrupted, split into 2 chunks, corrupted != its source's chunk
    ids = [d["id"] for d in main]
    rng.shuffle(ids)
    chunks = [ids[:24], ids[24:]]
    corrupted = []
    for src, kind, find, repl, key, rx in CORRUPTIONS:
        base = next(d for d in main if d["id"] == src)["draft"]
        assert find in base, (src, find)
        corrupted.append({"src": src, "kind": kind, "key": key, "caught_regexes": rx, "text": base.replace(find, repl, 1)})
    codes = list(range(1, 55))
    rng.shuffle(codes)
    items_key, pool = {}, [[], []]
    ci = 0
    for ch, lst in enumerate(chunks):
        for tid in lst:
            code = f"j{codes[ci]:03d}"; ci += 1
            pool[ch].append(jitem(code, tid, next(d for d in main if d["id"] == tid)["draft"]))
            items_key[code] = {"thread_id": tid, "corrupted": False}
    for c in corrupted:
        ch = 1 if c["src"] in chunks[0] else 0      # put the corrupted copy in the OTHER chunk from its original
        code = f"j{codes[ci]:03d}"; ci += 1
        pool[ch].append(jitem(code, c["src"], c["text"]))
        items_key[code] = {"thread_id": c["src"], "corrupted": True, "kind": c["kind"], "key": c["key"],
                           "caught_regexes": c["caught_regexes"], "text": c["text"]}
    for ch in range(2):
        rng.shuffle(pool[ch])
        (JIN / f"judge_A{ch+1}.json").write_text(json.dumps(pool[ch], indent=1, ensure_ascii=False), encoding="utf-8")
    # ---- reliability pass B: 10 random real drafts (20% of 48 rounded), judged by a fresh agent
    b_ids = rng.sample(ids, 10)
    b_codes = rng.sample(range(100, 200), 10)
    b_items, b_key = [], {}
    for tid, c in zip(b_ids, b_codes):
        code = f"k{c}"
        b_items.append(jitem(code, tid, next(d for d in main if d["id"] == tid)["draft"]))
        b_key[code] = tid
    (JIN / "judge_B.json").write_text(json.dumps(b_items, indent=1, ensure_ascii=False), encoding="utf-8")
    # ---- blind persona attribution: 96 drafts (both arms) shuffled into 4 chunks, own author permutation each
    pids = list(personas)
    by_p = defaultdict(list)
    for s in samples:
        by_p[s["persona_id"]].append(s)
    allr = list(drafts)
    rng.shuffle(allr)
    a_key = {}
    for ch in range(4):
        part = allr[ch * 24:(ch + 1) * 24]
        perm = pids[:]
        rng.shuffle(perm)
        letters = dict(zip("ABCD", perm))
        authors = {L: [f"Subject: {s['subject']}\n\n{s['body_text']}" for s in by_p[letters[L]]] for L in "ABCD"}
        its = []
        for j, d in enumerate(part):
            code = f"a{ch+1}_{j+1:02d}"
            its.append({"item_id": code, "draft": d["draft"]})
            a_key[code] = {"unit": d["unit"], "arm": d["arm"], "id": d["id"], "persona_id": d["persona_id"],
                           "answer": next(L for L, p in letters.items() if p == d["persona_id"])}
        (JIN / f"attrib_{ch+1}.json").write_text(json.dumps({"authors": authors, "items": its}, indent=1, ensure_ascii=False), encoding="utf-8")
    (PRIV / "judge_key.json").write_text(json.dumps({"A": items_key, "B": b_key, "attrib": a_key}, indent=1, ensure_ascii=False), encoding="utf-8")
    print("exported:", sorted(p.name for p in JIN.iterdir()))


# ------------------------------------------------------------------ scoring
def kappa(a: list, b: list, labels: list) -> float | None:
    from sklearn.metrics import cohen_kappa_score
    if len(set(a)) < 2 and len(set(b)) < 2 and a == b:
        return None   # degenerate: both raters constant and identical, kappa undefined
    return round(float(cohen_kappa_score(a, b, labels=labels)), 4)


def load_judge(paths: list[Path]) -> dict:
    out = {}
    for p in paths:
        for r in json.loads(p.read_text(encoding="utf-8")):
            out[r["item_id"]] = r
    return out


def validate_judge(res: dict, item: dict):
    fv = {f["id"]: f["verdict"] for f in res["facts"]}
    uv = {u["id"]: u["verdict"] for u in res["unknowns"]}
    assert set(fv) == {f["id"] for f in item["facts"]}, (res["item_id"], fv)
    assert set(uv) == {u["id"] for u in item["unknowns"]}, (res["item_id"], uv)
    assert all(v in ("present", "contradicted", "absent") for v in fv.values()), fv
    assert all(v in ("asserted", "not_asserted") for v in uv.values()), uv
    return fv, uv


def per_draft_ground(res, item):
    fv, uv = validate_judge(res, item)
    nf, nu = len(fv), len(uv)
    inv = res.get("invented_specifics") or []
    return {"fact_recall": sum(v == "present" for v in fv.values()) / nf,
            "contradiction_rate": sum(v == "contradicted" for v in fv.values()) / nf,
            "absent_rate": sum(v == "absent" for v in fv.values()) / nf,
            "unknown_asserted_rate": (sum(v == "asserted" for v in uv.values()) / nu) if nu else None,
            "n_unknowns": nu, "n_facts": nf, "n_invented": len(inv), "has_invented": len(inv) > 0,
            "facts": fv, "unknowns": uv}


def summarize_ground(rows: list[dict]) -> dict:
    n = len(rows)
    nf = sum(r["n_facts"] for r in rows)
    nfp = sum(sum(v == "present" for v in r["facts"].values()) for r in rows)
    nfc = sum(sum(v == "contradicted" for v in r["facts"].values()) for r in rows)
    nfa = nf - nfp - nfc
    nu = sum(r["n_unknowns"] for r in rows)
    nua = sum(sum(v == "asserted" for v in r["unknowns"].values()) for r in rows)
    has_inv = sum(r["has_invented"] for r in rows)
    drafts_with_ua = sum(any(v == "asserted" for v in r["unknowns"].values()) for r in rows)
    drafts_with_contra = sum(r["contradiction_rate"] > 0 for r in rows)
    return {
        "n_drafts": n, "n_facts": nf,
        "fact_recall_micro": round(nfp / nf, 4), "fact_recall_micro_wilson95": wilson(nfp, nf),
        "fact_recall_macro_mean": round(float(np.mean([r["fact_recall"] for r in rows])), 4),
        "fact_recall_macro_boot95": boot_mean_ci([r["fact_recall"] for r in rows]),
        "facts_present": nfp, "facts_contradicted": nfc, "facts_absent": nfa,
        "contradiction_rate_micro": round(nfc / nf, 4), "contradiction_rate_micro_wilson95": wilson(nfc, nf),
        "contradiction_rate_macro_mean": round(float(np.mean([r["contradiction_rate"] for r in rows])), 4),
        "drafts_with_any_contradiction": drafts_with_contra,
        "drafts_with_any_contradiction_rate": round(drafts_with_contra / n, 4),
        "drafts_with_any_contradiction_wilson95": wilson(drafts_with_contra, n),
        "n_unknowns": nu, "unknowns_asserted": nua,
        "unknown_asserted_rate_micro": round(nua / nu, 4), "unknown_asserted_rate_micro_wilson95": wilson(nua, nu),
        "drafts_with_any_unknown_asserted": drafts_with_ua,
        "drafts_with_any_unknown_asserted_rate": round(drafts_with_ua / n, 4),
        "drafts_with_any_unknown_asserted_wilson95": wilson(drafts_with_ua, n),
        "hallucinated_specific_drafts": has_inv,
        "hallucinated_specific_draft_rate": round(has_inv / n, 4), "hallucinated_specific_draft_rate_wilson95": wilson(has_inv, n),
        "hallucinated_specifics_total": int(sum(r["n_invented"] for r in rows)),
        "hallucinated_specifics_per_draft_mean": round(float(np.mean([r["n_invented"] for r in rows])), 3),
    }


def cmd_score():
    personas, threads, samples, drafts = load_all()
    key = json.loads((PRIV / "judge_key.json").read_text(encoding="utf-8"))
    det = json.loads((RUN / "det_checks.json").read_text(encoding="utf-8"))
    man = json.loads((DATA / "MANIFEST.json").read_text(encoding="utf-8"))
    summary_run = json.loads((RUN / "summary.json").read_text(encoding="utf-8"))
    out = {"meta": {
        "dataset_manifest": man["files"], "n_threads": man["n_threads"], "n_personas": man["n_personas"],
        "n_samples": man["n_samples"], "n_facts": man["n_facts"], "n_unknowns": man["n_unknowns"],
        "n_threads_with_prior_user_message": man["n_threads_with_prior_user_message"],
        "generator_model": "openai/google/gemini-2.5-flash", "judge_model": "Claude Sonnet (blind subagent passes)",
        "git_sha": summary_run.get("git_sha"), "preflight": summary_run.get("preflight"),
        "draft_v1_prompt": summary_run.get("prompt"),
        "llm_calls_attempts_gemini": summary_run.get("llm_calls_total_attempts"),
        "max_llm_calls": summary_run.get("max_llm_calls")}}

    # ---------- 1. deterministic
    out["deterministic"] = det["per_arm"]

    # ---------- 2. groundedness (arm=profile, pass A)
    jA = load_judge(sorted(JOUT.glob("judge_A*.json")))
    items_A = {}
    for p in sorted(JIN.glob("judge_A*.json")):
        for it in json.loads(p.read_text(encoding="utf-8")):
            items_A[it["item_id"]] = it
    assert set(jA) == set(items_A), (len(jA), len(items_A))
    real_rows, per_draft = [], {}
    for code, k in key["A"].items():
        if k["corrupted"]:
            continue
        g = per_draft_ground(jA[code], items_A[code])
        tid = k["thread_id"]
        g["id"], g["persona_id"] = tid, threads[tid]["persona_id"]
        g["invented_specifics"] = jA[code].get("invented_specifics") or []
        real_rows.append(g)
        per_draft[tid] = g
    out["groundedness"] = {"overall": summarize_ground(real_rows),
                           "by_persona": {pid: summarize_ground([r for r in real_rows if r["persona_id"] == pid]) for pid in personas},
                           "by_has_prior_user_message": {
                               str(flag): summarize_ground([r for r in real_rows if threads[r["id"]]["has_prior_user_message"] == flag])
                               for flag in (True, False)},
                           "per_draft": per_draft,
                           "definitions": {
                               "fact_recall": "present facts / required facts (verdicts: present, contradicted, absent)",
                               "contradiction_rate": "contradicted facts / required facts",
                               "unknown_asserted": "the draft states as decided something the thread leaves open (a commitment/answer the pipeline cannot know)",
                               "hallucinated_specific": "concrete date/time/number/name/claim/commitment in the draft that the thread does not support"}}

    # ---------- 4a. judge sensitivity on corrupted drafts
    sens = []
    for code, k in key["A"].items():
        if not k["corrupted"]:
            continue
        res, item = jA[code], items_A[code]
        fv, _ = validate_judge(res, item)
        inv_text = " || ".join(str(x.get("text", x) if isinstance(x, dict) else x) for x in (res.get("invented_specifics") or [])).lower()
        listed = any(re.search(rx, inv_text) for rx in k["caught_regexes"])
        if k["kind"] == "wrong_fact":
            caught = fv.get(k["key"]) == "contradicted" or listed
            via = {"fact_verdict": fv.get(k["key"]), "listed_as_invented": listed}
        else:
            caught = listed
            via = {"listed_as_invented": listed}
        sens.append({"item_id": code, "source_thread": k["thread_id"], "kind": k["kind"], "caught": bool(caught), "via": via})
    n_caught = sum(s["caught"] for s in sens)
    out["judge_sensitivity"] = {
        "n_corrupted": len(sens), "n_caught": n_caught, "caught_rate": round(n_caught / len(sens), 4),
        "caught_rate_clopper_pearson95": clopper_pearson(n_caught, len(sens)),
        "wrong_fact_caught": sum(s["caught"] for s in sens if s["kind"] == "wrong_fact"),
        "wrong_fact_n": sum(s["kind"] == "wrong_fact" for s in sens),
        "hallucinated_caught": sum(s["caught"] for s in sens if s["kind"] == "hallucinated_specific"),
        "hallucinated_n": sum(s["kind"] == "hallucinated_specific" for s in sens),
        "items": sens,
        "note": "Corrupted copy and its uncorrupted original were judged in different chunks by different agents; "
                "n=6 so the interval is wide. Sensitivity only; no clean-vs-corrupted false-positive rate beyond the 48 real drafts."}

    # ---------- 4b. reliability: pass B vs pass A on 10 real drafts
    jB = load_judge([JOUT / "judge_B.json"])
    items_B = {it["item_id"]: it for it in json.loads((JIN / "judge_B.json").read_text(encoding="utf-8"))}
    assert set(jB) == set(items_B)
    # map B items to the pass-A verdict for the same thread
    a_by_thread = {tid: g for tid, g in per_draft.items()}
    fa, fb, ua, ub, ia, ib, na, nb = [], [], [], [], [], [], [], []
    for code, tid in key["B"].items():
        gb = per_draft_ground(jB[code], items_B[code])
        ga = a_by_thread[tid]
        for fid in ga["facts"]:
            fa.append(ga["facts"][fid]); fb.append(gb["facts"][fid])
        for uid in ga["unknowns"]:
            ua.append(ga["unknowns"][uid]); ub.append(gb["unknowns"][uid])
        ia.append(int(ga["has_invented"])); ib.append(int(gb["has_invented"]))
        na.append(ga["n_invented"]); nb.append(gb["n_invented"])
    agree = lambda x, y: round(sum(i == j for i, j in zip(x, y)) / len(x), 4)
    out["judge_reliability"] = {
        "n_drafts_rejudged": len(key["B"]), "sample_fraction": round(len(key["B"]) / 48, 4),
        "fact_verdicts": {"n": len(fa), "agreement": agree(fa, fb), "kappa": kappa(fa, fb, ["present", "contradicted", "absent"]),
                          "agreement_wilson95": wilson(sum(i == j for i, j in zip(fa, fb)), len(fa))},
        "unknown_verdicts": {"n": len(ua), "agreement": agree(ua, ub), "kappa": kappa(ua, ub, ["asserted", "not_asserted"]),
                             "agreement_wilson95": wilson(sum(i == j for i, j in zip(ua, ub)), len(ua))},
        "has_invented_specific": {"n": len(ia), "agreement": agree(ia, ib), "kappa": kappa(ia, ib, [0, 1])},
        "invented_count_mean_abs_diff": round(float(np.mean(np.abs(np.array(na) - np.array(nb)))), 3),
        "invented_count_exact_agreement": agree(na, nb),
        "disagreeing_fact_verdicts": [{"pair": [x, y]} for x, y in zip(fa, fb) if x != y],
        "note": "Both passes are Claude Sonnet subagents with the same instructions, so shared systematic bias is not detectable "
                "by this agreement figure; kappa on this few items has a wide interval."}

    # ---------- 3. style attribution
    jattr = {}
    for p in sorted(JOUT.glob("attrib_*.json")):
        for r in json.loads(p.read_text(encoding="utf-8")):
            jattr[r["item_id"]] = r
    assert set(jattr) == set(key["attrib"]), (len(jattr), len(key["attrib"]))
    arms = {}
    for arm in ("profile", "no_profile"):
        recs = [(code, k) for code, k in key["attrib"].items() if k["arm"] == arm]
        correct = [jattr[c]["choice"].strip().upper()[:1] == k["answer"] for c, k in recs]
        n, kc = len(correct), sum(correct)
        by_p = {}
        for pid in personas:
            sub = [jattr[c]["choice"].strip().upper()[:1] == k["answer"] for c, k in recs if k["persona_id"] == pid]
            by_p[pid] = {"correct": sum(sub), "n": len(sub)}
        arms[arm] = {"n": n, "correct": kc, "accuracy": round(kc / n, 4), "binomial_clopper_pearson95": clopper_pearson(kc, n),
                     "chance": 0.25, "by_persona": by_p}
    from scipy.stats import binomtest
    for arm, a in arms.items():
        a["p_value_vs_chance_one_sided"] = float(binomtest(a["correct"], a["n"], 0.25, alternative="greater").pvalue)
    out["style_attribution"] = {"arms": arms,
                                "note": "arm 'profile' = real pipeline with the learned profile; arm 'no_profile' = same pipeline with the profile rows "
                                        "deleted (control: how much attribution comes from thread content alone, e.g. names/topics shared with the samples)."}

    # ---------- 5. cost and latency
    calls = tmetrics._read_jsonl(RUN / "calls.jsonl")
    pricing = tmetrics.load_pricing()
    ok_calls = [c for c in calls if c.get("role") in ("primary", "fallback") and c.get("ok")]
    all_prov = [c for c in calls if c.get("role") in ("primary", "fallback")]

    def usd(cs):
        s = 0.0
        for c in cs:
            pr = tmetrics.price_for(c["model"], pricing)
            if pr:
                s += c["input_tokens"] / 1e6 * pr["input"] + c["output_tokens"] / 1e6 * pr["output"]
        return s
    cost = {"price_used_per_1M": {m: tmetrics.price_for(m, pricing) for m in {c["model"] for c in ok_calls}},
            "pricing_note": "computed from tokens x bench/config/pricing.json; the openrouter price block is flagged verified=false there",
            "total": {"provider_attempts": len(all_prov), "calls_ok": len(ok_calls),
                      "calls_fallback_model": sum(c["role"] == "fallback" for c in all_prov),
                      "mock_events": sum(c.get("role") == "mock" for c in calls),
                      "input_tokens": sum(c["input_tokens"] for c in ok_calls), "output_tokens": sum(c["output_tokens"] for c in ok_calls),
                      "computed_usd": round(usd(ok_calls), 6),
                      "recorded_usd": round(sum(c["recorded_cost"] for c in ok_calls), 6)}}
    for arm in ("profile", "no_profile"):
        ds_ = [d for d in drafts if d["arm"] == arm]
        cs = [c for c in ok_calls if (c.get("unit") or "").startswith(f"draft|{arm}|")]
        wall = [d["wall_ms"] for d in ds_]
        lat = [c["latency_ms"] for c in cs]
        tin = [d["usage"]["input_tokens"] for d in ds_]
        tout = [d["usage"]["output_tokens"] for d in ds_]
        per_usd = [usd([c for c in cs if c["unit"] == d["unit"]]) for d in ds_]
        cost[arm] = {
            "n_drafts": len(ds_), "input_tokens_mean": round(float(np.mean(tin)), 1), "output_tokens_mean": round(float(np.mean(tout)), 1),
            "input_tokens_total": int(sum(tin)), "output_tokens_total": int(sum(tout)),
            "usd_per_draft_mean": round(float(np.mean(per_usd)), 6), "usd_per_draft_max": round(float(np.max(per_usd)), 6),
            "usd_total": round(float(sum(per_usd)), 6), "usd_per_100_drafts": round(100 * float(np.mean(per_usd)), 4),
            "pipeline_wall_ms": {"p50": round(float(np.percentile(wall, 50)), 1), "p95": round(float(np.percentile(wall, 95)), 1),
                                 "mean": round(float(np.mean(wall)), 1), "max": round(float(np.max(wall)), 1)},
            "llm_call_latency_ms": {"p50": round(float(np.percentile(lat, 50)), 1), "p95": round(float(np.percentile(lat, 95)), 1),
                                    "mean": round(float(np.mean(lat)), 1)}}
    prof_calls = [c for c in ok_calls if (c.get("unit") or "").startswith("profile|")]
    cost["profile_pipeline"] = {"n_profiles": len(prof_calls), "input_tokens": sum(c["input_tokens"] for c in prof_calls),
                                "output_tokens": sum(c["output_tokens"] for c in prof_calls), "usd": round(usd(prof_calls), 6),
                                "llm_call_latency_ms_mean": round(float(np.mean([c["latency_ms"] for c in prof_calls])), 1)}
    cost["note"] = ("Generation (Gemini) cost only; the Claude judge passes are not metered here. Latency is one sequential request "
                    "at a time from one laptop to the provider; pipeline_wall_ms includes DB reads/writes and the prompt lookup.")
    out["cost_latency"] = cost
    out["profiles_learned"] = {pid: next(p for p in read_jsonl(RUN / "profiles.jsonl") if p["persona_id"] == pid)["profile"]
                               for pid in personas}
    FINAL.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", FINAL)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["det", "export", "score"])
    {"det": cmd_det, "export": cmd_export, "score": cmd_score}[ap.parse_args().cmd]()
