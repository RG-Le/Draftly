#!/usr/bin/env python3
"""Section 8b: draft_v1 vs draft_v2 comparison (dev/held-out split, blind mixed judging, paired bootstrap).

    "$BENCH_PY" bench/drafts/analyze_v2.py export   # mixed, shuffled, unlabeled judge inputs (v1 + v2 drafts) + private key
    "$BENCH_PY" bench/drafts/analyze_v2.py score    # ingest judge outputs -> bench/results/draft_eval_v2.json

v1 drafts: bench/results/drafts/drafts.jsonl (arm=profile, NOT regenerated).  v2 drafts: bench/results/drafts_v2/drafts.jsonl.
Judge protocol: bench/drafts/judge_protocol.md.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from bench.drafts import analyze_drafts as A  # noqa: E402
from bench.triage import metrics as tmetrics  # noqa: E402

V2 = A.RES / "drafts_v2"
DEV_RUNS = A.RES / "drafts_v2_dev"
JIN, JOUT, PRIV = V2 / "judge_inputs", V2 / "judge_outputs", V2 / "private"
FINAL = A.RES / "draft_eval_v2.json"
N_CHUNKS = 4


def load_versions():
    personas, threads, _, v1_all = A.load_all()
    v1 = {d["id"]: d for d in v1_all if d["arm"] == "profile"}
    v2 = {d["id"]: d for d in A.read_jsonl(V2 / "drafts.jsonl") if d["arm"] == "profile"}
    assert len(v1) == len(v2) == 48 and all(d["valid"] for d in v1.values()) and all(d["valid"] for d in v2.values())
    return personas, threads, v1, v2


def cmd_export():
    personas, threads, v1, v2 = load_versions()
    for d in (JIN, JOUT, PRIV):
        d.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261129)
    pool = [(tid, "v1", v1[tid]["draft"]) for tid in v1] + [(tid, "v2", v2[tid]["draft"]) for tid in v2]
    rng.shuffle(pool)
    codes = list(range(1, len(pool) + 1))
    rng.shuffle(codes)
    key, items = {}, []
    for (tid, ver, text), c in zip(pool, codes):
        code = f"m{c:03d}"
        t = threads[tid]
        items.append({"item_id": code, "thread": A.render_thread(t, personas[t["persona_id"]]),
                      "facts": t["facts"], "unknowns": t["unknowns"], "draft": text})
        key[code] = {"thread_id": tid, "version": ver}
    per = len(items) // N_CHUNKS
    for i in range(N_CHUNKS):
        (JIN / f"mixed_{i+1}.json").write_text(json.dumps(items[i * per:(i + 1) * per], indent=1, ensure_ascii=False), encoding="utf-8")
    (PRIV / "mixed_key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print("exported", len(items), "items in", N_CHUNKS, "chunks")


# ------------------------------------------------------------------ metrics from per-thread rows
def metric_fns():
    """name -> fn(list of per-thread rows) -> value.  Each row: g (judge groundedness) and d (deterministic checks)."""
    def micro(rows, key, val):
        n = sum(len(r["g"][key]) for r in rows)
        k = sum(sum(v == val for v in r["g"][key].values()) for r in rows)
        return k / n
    return {
        "fact_recall": lambda rows: micro(rows, "facts", "present"),
        "contradiction_rate": lambda rows: micro(rows, "facts", "contradicted"),
        "invented_specific_draft_rate": lambda rows: float(np.mean([r["g"]["has_invented"] for r in rows])),
        "unknown_asserted_draft_rate": lambda rows: float(np.mean([any(v == "asserted" for v in r["g"]["unknowns"].values()) for r in rows])),
        "unknown_asserted_micro": lambda rows: micro(rows, "unknowns", "asserted"),
        "placeholder_rate": lambda rows: float(np.mean([not r["d"]["checks"]["no_unfilled_placeholders"] for r in rows])),
        "all_six_pass_rate": lambda rows: float(np.mean([all(r["d"]["checks"].values()) for r in rows])),
    }


def paired_boot(rows1, rows2, fns, n_boot=10000, seed=0):
    """Resample THREADS with replacement; the same resampled threads are used for both versions (paired)."""
    rng = np.random.default_rng(seed)
    n = len(rows1)
    idx_all = [rng.integers(0, n, n) for _ in range(n_boot)]
    out = {}
    for name, fn in fns.items():
        diffs = np.array([fn([rows2[i] for i in idx]) - fn([rows1[i] for i in idx]) for idx in idx_all])
        a, b = fn(rows1), fn(rows2)
        out[name] = {"v1": round(a, 4), "v2": round(b, 4), "diff_v2_minus_v1": round(b - a, 4),
                     "diff_ci95": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)],
                     "n_threads": n}
    return out


def load_ground():
    key = json.loads((PRIV / "mixed_key.json").read_text(encoding="utf-8"))
    jall = A.load_judge(sorted(JOUT.glob("mixed_*.json")))
    items = {}
    for p in sorted(JIN.glob("mixed_*.json")):
        for it in json.loads(p.read_text(encoding="utf-8")):
            items[it["item_id"]] = it
    assert set(jall) == set(items) == set(key), (len(jall), len(items), len(key))
    g = {"v1": {}, "v2": {}}
    for code, k in key.items():
        gg = A.per_draft_ground(jall[code], items[code])
        gg["invented_specifics"] = jall[code].get("invented_specifics") or []
        g[k["version"]][k["thread_id"]] = gg
    return g


def counts(rs):
    return {"n_drafts": len(rs),
            "facts_present": sum(sum(v == "present" for v in r["g"]["facts"].values()) for r in rs),
            "n_facts": sum(len(r["g"]["facts"]) for r in rs),
            "facts_contradicted": sum(sum(v == "contradicted" for v in r["g"]["facts"].values()) for r in rs),
            "unknowns_asserted": sum(sum(v == "asserted" for v in r["g"]["unknowns"].values()) for r in rs),
            "n_unknowns": sum(len(r["g"]["unknowns"]) for r in rs),
            "drafts_with_unknown_asserted": sum(any(v == "asserted" for v in r["g"]["unknowns"].values()) for r in rs),
            "drafts_with_invented_specific": sum(r["g"]["has_invented"] for r in rs),
            "invented_specifics_total": sum(r["g"]["n_invented"] for r in rs),
            "drafts_with_placeholder": sum(not r["d"]["checks"]["no_unfilled_placeholders"] for r in rs),
            "all_six_pass": sum(all(r["d"]["checks"].values()) for r in rs),
            **{f"pass_{k}": sum(r["d"]["checks"][k] for r in rs) for k in rs[0]["d"]["checks"]}}


def cmd_score():
    personas, threads, v1, v2 = load_versions()
    split = json.loads((A.DATA / "split.json").read_text(encoding="utf-8"))
    g = load_ground()
    dets = {"v1": {}, "v2": {}}
    for ver, drafts in (("v1", v1), ("v2", v2)):
        for tid, d in drafts.items():
            dets[ver][tid] = A.det_checks(d, personas[d["persona_id"]], threads[tid])
    fns = metric_fns()

    def rows_for(ver, ids):
        return [{"id": t, "g": g[ver][t], "d": dets[ver][t]} for t in ids]

    out = {"meta": {"split_file": "bench/drafts/data/split.json", "split_seed": split["seed"], "n_dev": len(split["dev"]),
                    "n_test": len(split["test"]), "generator_model": "openai/google/gemini-2.5-flash",
                    "judge_model": "Claude (the same agent session that wrote the v2 prompt, not separate subagents: 4 helper judges stalled); 12 chunks of 8 items, 48 v1 + 48 v2 drafts shuffled and unlabelled; verdicts in judge_outputs/mixed_c*.json",
                    "v1_source": "bench/results/drafts/drafts.jsonl (arm profile); not regenerated",
                    "v2_prompt": json.loads((V2 / "summary.json").read_text(encoding="utf-8"))["prompt"],
                    "bootstrap": "10000 resamples of threads with replacement, paired (same threads for v1 and v2), percentile 95% CI",
                    "dev_iterations_used": 3, "dev_iteration_selected": 2,
                    "post_generation_guard": "none (prompt-only change)"}}
    for name, ids in (("held_out_32", split["test"]), ("all_48", sorted(threads)), ("dev_16", split["dev"])):
        r1, r2 = rows_for("v1", ids), rows_for("v2", ids)
        out[name] = paired_boot(r1, r2, fns)
        out[name]["counts"] = {"v1": counts(r1), "v2": counts(r2)}
    out["held_out_by_has_prior_user_message"] = {}
    for flag in (True, False):
        ids = [t for t in split["test"] if threads[t]["has_prior_user_message"] == flag]
        r1, r2 = rows_for("v1", ids), rows_for("v2", ids)
        out["held_out_by_has_prior_user_message"][str(flag)] = {
            "n_threads": len(ids),
            **{k: {"v1": round(fns[k](r1), 4), "v2": round(fns[k](r2), 4)} for k in
               ("fact_recall", "contradiction_rate", "unknown_asserted_draft_rate", "invented_specific_draft_rate")}}

    # agreement of this mixed pass on the v1 drafts with the original WP11 judging of the same v1 drafts
    old = json.loads(A.FINAL.read_text(encoding="utf-8"))["groundedness"]["per_draft"]
    fa, fb, ua, ub, ia, ib = [], [], [], [], [], []
    for tid, gg in g["v1"].items():
        for fid in gg["facts"]:
            fa.append(old[tid]["facts"][fid]); fb.append(gg["facts"][fid])
        for uid in gg["unknowns"]:
            ua.append(old[tid]["unknowns"][uid]); ub.append(gg["unknowns"][uid])
        ia.append(int(old[tid]["has_invented"])); ib.append(int(gg["has_invented"]))
    ag = lambda x, y: round(sum(i == j for i, j in zip(x, y)) / len(x), 4)
    out["v1_rejudge_vs_wp11"] = {
        "note": "same 48 v1 drafts: WP11 judging (original pass) vs this blind mixed pass (different agents; the WP11 judge prompt text was "
                "not saved, so bench/drafts/judge_protocol.md is a reconstruction from the written definitions)",
        "fact_verdicts": {"n": len(fa), "agreement": ag(fa, fb), "kappa": A.kappa(fa, fb, ["present", "contradicted", "absent"])},
        "unknown_verdicts": {"n": len(ua), "agreement": ag(ua, ub), "kappa": A.kappa(ua, ub, ["asserted", "not_asserted"])},
        "has_invented_specific": {"n": len(ia), "agreement": ag(ia, ib), "kappa": A.kappa(ia, ib, [0, 1])},
        "v1_drafts_with_unknown_asserted": {"this_pass": sum(any(v == "asserted" for v in gg["unknowns"].values()) for gg in g["v1"].values()),
                                            "wp11": sum(any(v == "asserted" for v in o["unknowns"].values()) for o in old.values())},
        "v1_drafts_with_invented_specific": {"this_pass": sum(gg["has_invented"] for gg in g["v1"].values()),
                                             "wp11": sum(o["has_invented"] for o in old.values())}}

    # ---------- cost / latency per draft (generation only): v1 from the WP11 calls log, v2 from this run
    pricing = tmetrics.load_pricing()

    def usd(cs):
        s = 0.0
        for c in cs:
            pr = tmetrics.price_for(c["model"], pricing)
            if pr:
                s += c["input_tokens"] / 1e6 * pr["input"] + c["output_tokens"] / 1e6 * pr["output"]
        return s

    def ok_calls(run_dir):
        return [c for c in tmetrics._read_jsonl(run_dir / "calls.jsonl") if c.get("role") in ("primary", "fallback") and c.get("ok")]

    def cost_block(run_dir, drafts):
        cs = [c for c in ok_calls(run_dir) if (c.get("unit") or "").startswith("draft|profile|")]
        ds = list(drafts.values())
        wall = [d["wall_ms"] for d in ds]
        lat = [c["latency_ms"] for c in cs]
        per_usd = [usd([c for c in cs if c["unit"] == d["unit"]]) for d in ds]
        return {"n_drafts": len(ds), "input_tokens_mean": round(float(np.mean([d["usage"]["input_tokens"] for d in ds])), 1),
                "output_tokens_mean": round(float(np.mean([d["usage"]["output_tokens"] for d in ds])), 1),
                "usd_per_draft_mean": round(float(np.mean(per_usd)), 6), "usd_per_100_drafts": round(100 * float(np.mean(per_usd)), 4),
                "pipeline_wall_ms": {"p50": round(float(np.percentile(wall, 50)), 1), "p95": round(float(np.percentile(wall, 95)), 1)},
                "llm_call_latency_ms": {"p50": round(float(np.percentile(lat, 50)), 1), "p95": round(float(np.percentile(lat, 95)), 1)},
                "draft_words_mean": round(float(np.mean([len(d["draft"].split()) for d in ds])), 1)}
    out["cost_latency"] = {"v1": cost_block(A.RUN, v1), "v2": cost_block(V2, v2)}
    runs = [V2] + sorted(DEV_RUNS.glob("iter*"))
    allc = [c for r in runs for c in tmetrics._read_jsonl(r / "calls.jsonl")]
    out["spend"] = {"gemini_provider_calls_total": sum(c.get("role") in ("primary", "fallback") for c in allc), "cap": 300,
                    "computed_usd_total": round(usd([c for c in allc if c.get("role") in ("primary", "fallback") and c.get("ok")]), 4),
                    "final_run_provider_calls": sum(c.get("role") in ("primary", "fallback") for c in tmetrics._read_jsonl(V2 / "calls.jsonl")),
                    "mock_events": sum(c.get("role") == "mock" for c in allc),
                    "note": "Provider attempts across 3 dev iterations (4 profiles + 16 drafts + preflight each) and the final 48-thread run "
                            "(4 profiles + 48 drafts + preflight); the Claude judge passes are not metered."}
    out["per_thread"] = {tid: {"split": "dev" if tid in split["dev"] else "test",
                               **{ver: {"unknowns_asserted": [u for u, v in g[ver][tid]["unknowns"].items() if v == "asserted"],
                                        "facts": g[ver][tid]["facts"], "n_invented": g[ver][tid]["n_invented"],
                                        "invented_specifics": g[ver][tid]["invented_specifics"],
                                        "det_failed": [k for k, v in dets[ver][tid]["checks"].items() if not v]}
                                  for ver in ("v1", "v2")}} for tid in sorted(threads)}
    # deterministic checks only for the three dev iterations (the dev drafts were read by hand, not judged; no judge numbers exist for iter1/iter3)
    out["dev_iterations"] = {}
    for it in sorted(DEV_RUNS.glob("iter*")):
        ds = A.read_jsonl(it / "drafts.jsonl")
        agg = A.agg_checks([A.det_checks(d, personas[d["persona_id"]], threads[d["id"]]) for d in ds])
        out["dev_iterations"][it.name] = {"n_drafts": len(ds), "all_six_pass": agg["all_six_pass"]["pass"],
                                          **{f"pass_{k}": v["pass"] for k, v in agg["primary"].items()},
                                          "draft_words_mean": round(float(np.mean([len(d["draft"].split()) for d in ds])), 1)}
    FINAL.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for nm in ("held_out_32", "all_48", "dev_16"):
        print(nm)
        for k, v in out[nm].items():
            if k != "counts":
                print(f"  {k:30s} v1={v['v1']:.3f} v2={v['v2']:.3f} diff={v['diff_v2_minus_v1']:+.3f} CI={v['diff_ci95']}")
        print("  counts", out[nm]["counts"])
    print(json.dumps(out["cost_latency"], indent=1))
    print(out["spend"])
    print(json.dumps(out["v1_rejudge_vs_wp11"], indent=1))
    print(json.dumps(out["held_out_by_has_prior_user_message"], indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["export", "score"])
    {"export": cmd_export, "score": cmd_score}[ap.parse_args().cmd]()
