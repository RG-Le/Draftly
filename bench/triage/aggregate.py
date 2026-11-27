"""Aggregate the WP4 triage run dirs into results/triage_quality.json, triage_cost.json, triage_calls.jsonl.

Usage (from anywhere):  python bench/triage/aggregate.py
Reads bench/results/triage_runs/<arm_key>/ (written by run_triage_eval.py); recomputes everything from the raw
threads.jsonl / calls.jsonl / checkpoint.jsonl with metrics.py, so nothing is hand-entered.
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "bench" / "results" / "triage_runs"
OUT = ROOT / "bench" / "results"
ARMS = {  # key -> (dir, arm, batch_size)
    "naive_single": ("naive_single", "naive_single", None),
    "single": ("single", "single", None),
    "batch_25": ("batch25", "batch", 25),
    "batch_10": ("batch10", "batch", 10),
    "batch_50": ("batch50", "batch", 50),
}


def repeat_of(unit: str):
    p = unit.split("|")
    if len(p) > 1 and p[1].startswith("r") and p[1][1:].isdigit():
        return int(p[1][1:])
    return None


def cost_block(calls, ckpt, threads, pricing):
    """Efficiency for one set of (calls, checkpoint, threads)."""
    n = len(threads)
    n_llm = sum(t.get("observed_path") == "llm" for t in threads)
    e = M.efficiency(calls, ckpt, n, pricing)
    wall = e["wall_s_unit_sum"]
    prov = e["provider_attempts"]
    tok = e["input_tokens"] + e["output_tokens"]
    cost = e["computed_cost_usd"]
    n100, n100l = n / 100, (n_llm / 100 or 1)
    e["n_thread_runs"] = n
    e["n_llm_routed_thread_runs"] = n_llm
    e["per_100_threads"] = {"calls": round(prov / n100, 3), "tokens": round(tok / n100, 1),
                            "input_tokens": round(e["input_tokens"] / n100, 1),
                            "output_tokens": round(e["output_tokens"] / n100, 1),
                            "computed_cost_usd": round(cost / n100, 6), "wall_s": round(wall / n100, 2)}
    e["per_100_llm_routed_threads"] = {"calls": round(prov / n100l, 3), "tokens": round(tok / n100l, 1),
                                       "computed_cost_usd": round(cost / n100l, 6),
                                       "wall_s": round(wall / n100l, 2)}
    return e


def worst_pairs(cm, k=8):
    labels, rows = cm["labels"], cm["rows_gold_cols_pred"]
    pr = [{"gold": labels[i], "pred": labels[j], "count": rows[i][j]}
          for i in range(len(labels)) for j in range(len(labels)) if i != j and rows[i][j]]
    return sorted(pr, key=lambda x: -x["count"])[:k]


def main():
    pricing = M.load_pricing()
    manifest = json.loads((ROOT / "bench/data/MANIFEST.json").read_text())
    data = {}
    for key, (d, arm, bs) in ARMS.items():
        if not (RUNS / d / "checkpoint.jsonl").exists():
            continue
        run = M.read_run(RUNS / d)
        summ = json.loads((RUNS / d / "summary.json").read_text()) if (RUNS / d / "summary.json").exists() else {}
        data[key] = {"dir": d, "arm": arm, "bs": bs, "run": run, "summary": summ}

    # ------------------------------------------------------------ quality
    quality = {"_meta": {
        "dataset": manifest["file"], "dataset_sha256": manifest["sha256"], "n_threads": manifest["n"],
        "bootstrap": "1000-sample percentile bootstrap, clustered by thread id (all repeats of a thread resampled together), seed 0",
        "accuracy_counts_invalid_as_wrong": True,
        "note": "Metadata-only classifier: the pipeline sees From/Subject/CC flag, never the email body.",
        "git_sha": next(iter(data.values()))["summary"].get("git_sha") if data else None,
    }, "arms": {}}
    for key, v in data.items():
        th = v["run"]["threads"]
        q = M.quality(th)
        hard_llm = [t for t in th if t["difficulty"] == "hard" and t["expected_path"] == "llm"]
        q["hard_llm_path"] = M._slice_metrics(hard_llm, 1000) if hard_llm else {"n": 0}
        arm = {"arm": v["arm"], "batch_size": v["bs"], "n_thread_runs": len(th),
               "n_repeats": len({t["repeat"] for t in th}),
               "quality": q, "routing": M.routing(th), "validity": M.validity(th),
               "worst_confusion_pairs": {s: worst_pairs(q[s]["confusion_matrix"])
                                         for s in ("overall", "llm_path", "hard") if s in q},
               "per_repeat": {}}
        for r in sorted({t["repeat"] for t in th}):
            rs = [t for t in th if t["repeat"] == r]
            arm["per_repeat"][str(r)] = {
                "accuracy": round(sum(t["pred"] == t["gold_label"] for t in rs) / len(rs), 4),
                "llm_path_accuracy": round(np.mean([t["pred"] == t["gold_label"] for t in rs if t["expected_path"] == "llm"]), 4)}
        accs = [x["accuracy"] for x in arm["per_repeat"].values()]
        arm["accuracy_across_repeats"] = {"mean": round(statistics.mean(accs), 4), "min": min(accs), "max": max(accs)}
        quality["arms"][key] = arm

    # per-thread stability across repeats (do repeated runs agree?)
    for key, v in data.items():
        by = defaultdict(set)
        for t in v["run"]["threads"]:
            by[t["id"]].add(t["pred"])
        quality["arms"][key]["prediction_stability"] = {
            "threads_with_identical_pred_across_repeats_pct": round(100 * sum(len(s) == 1 for s in by.values()) / len(by), 2)}

    # single vs batch slice table + paired comparisons
    def pick(arm_key, sl):
        s = quality["arms"][arm_key]["quality"].get(sl)
        if not s or "accuracy" not in s:
            return None
        return {k: s[k] for k in ("n", "accuracy", "accuracy_ci95", "macro_f1", "macro_f1_ci95")}
    quality["single_vs_batch25"] = {sl: {"single": pick("single", sl), "batch_25": pick("batch_25", sl)}
                                    for sl in ("overall", "llm_path", "heuristic_path", "hard", "hard_llm_path", "easy")
                                    if "single" in data and "batch_25" in data}
    quality["paired"] = {}
    pairs = [("single", "batch_25"), ("single", "naive_single"), ("single", "batch_10"), ("single", "batch_50")]
    for a, b in pairs:
        if a in data and b in data:
            quality["paired"][f"{a}_vs_{b}"] = M.compare(data[a]["run"]["threads"], data[b]["run"]["threads"])
            # hard-only paired
            ha = [t for t in data[a]["run"]["threads"] if t["difficulty"] == "hard"]
            hb = [t for t in data[b]["run"]["threads"] if t["difficulty"] == "hard"]
            quality["paired"][f"{a}_vs_{b}"]["hard"] = M.compare(ha, hb)["all"]
    (OUT / "triage_quality.json").write_text(json.dumps(quality, indent=2), encoding="utf-8")

    # ------------------------------------------------------------ cost
    cost = {"_meta": {
        "unit_note": "per_100_threads = per 100 thread-runs (all threads incl. heuristic-resolved); per_100_llm_routed_threads = per 100 thread-runs that reached the LLM.",
        "computed_cost": "input_tokens/1e6*price_in + output_tokens/1e6*price_out from bench/config/pricing.json (gateway-served openai/google/* ids use the 'openrouter' block, which is unverified and assumed equal to Google list)",
        "wall_clock": "sum of per-unit wall times with --concurrency 1 (== elapsed). One single-arm unit = one thread; one batch unit = one chunk of up to batch_size LLM threads of one persona.",
        "pricing_file": "bench/config/pricing.json",
        "preflight_and_orphan_calls": "excluded from per-arm numbers, included in total_spend",
    }, "arms": {}}
    total = {"computed_usd": 0.0, "recorded_usd": 0.0, "calls_all": 0, "calls_failed": 0}
    all_calls_out = []
    for key, v in data.items():
        run = v["run"]
        th, calls, ck = run["threads"], run["calls"], run["checkpoint"]
        blk = cost_block(calls, ck, th, pricing)
        blk["omission_rate_of_llm_routed"] = M.validity(th)["omission_rate_of_llm_routed"]
        blk["omitted"] = M.validity(th)["omitted"]
        blk["invalid"] = M.validity(th)["invalid"]
        blk["invalid_rate"] = M.validity(th)["invalid_rate"]
        blk["invalid_reasons"] = M.validity(th)["reasons"]
        blk["heuristic_resolution_pct_of_threads"] = M.routing(th)["heuristic_resolution_pct"]
        blk["recorded_vs_computed_usd"] = {"recorded": blk["recorded_cost_usd"], "computed": blk["computed_cost_usd"],
                                           "ratio_recorded_over_computed": round(blk["recorded_cost_usd"] / blk["computed_cost_usd"], 4) if blk["computed_cost_usd"] else None}
        blk["primary_fallback_split"] = {"ok_by_role": blk["ok_by_role"], "attempts_primary": blk["calls_primary"],
                                         "attempts_fallback": blk["calls_fallback"], "answering_models": blk["answering_models"]}
        # per repeat
        reps = sorted({t["repeat"] for t in th})
        per = {}
        for r in reps:
            tr = [t for t in th if t["repeat"] == r]
            cr = [c for c in calls if repeat_of(c.get("unit", "")) == r]
            kr = [c for c in ck if repeat_of(c["unit"]) == r]
            b = cost_block(cr, kr, tr, pricing)
            per[str(r)] = {"calls": b["provider_attempts"], "input_tokens": b["input_tokens"], "output_tokens": b["output_tokens"],
                           "computed_cost_usd": b["computed_cost_usd"], "per_100_threads": b["per_100_threads"],
                           "per_100_llm_routed_threads": b["per_100_llm_routed_threads"],
                           "call_latency_ms": b["call_latency_ms"]}
        blk["per_repeat"] = per
        if len(reps) > 1:
            def mr(f):
                xs = [f(p) for p in per.values()]
                return {"mean": round(statistics.mean(xs), 5), "min": round(min(xs), 5), "max": round(max(xs), 5)}
            blk["mean_and_range_across_repeats"] = {
                "calls_per_100_threads": mr(lambda p: p["per_100_threads"]["calls"]),
                "tokens_per_100_threads": mr(lambda p: p["per_100_threads"]["tokens"]),
                "computed_usd_per_100_threads": mr(lambda p: p["per_100_threads"]["computed_cost_usd"]),
                "wall_s_per_100_threads": mr(lambda p: p["per_100_threads"]["wall_s"]),
                "mean_call_latency_ms": mr(lambda p: p["call_latency_ms"]["mean"]),
                "p95_call_latency_ms": mr(lambda p: p["call_latency_ms"]["p95"]),
            }
        # total spend: every raw call incl. preflight + orphans + failed
        raw = M._read_jsonl(RUNS / v["dir"] / "calls.jsonl")
        eall = M.efficiency(raw, [], 1, pricing)
        blk["spend_all_raw_calls"] = {"calls_all": len(raw), "provider_attempts": eall["provider_attempts"],
                                      "calls_failed": eall["calls_failed"], "computed_usd": eall["computed_cost_usd"],
                                      "recorded_usd": eall["recorded_cost_usd"],
                                      "unpriced_calls_by_model": eall["unpriced_calls_by_model"]}
        total["computed_usd"] += eall["computed_cost_usd"]
        total["recorded_usd"] += eall["recorded_cost_usd"]
        total["calls_all"] += len(raw)
        total["calls_failed"] += eall["calls_failed"]
        blk["arm"], blk["batch_size"], blk["n_repeats"] = v["arm"], v["bs"], len(reps)
        blk["exit_code"] = v["summary"].get("exit_code")
        blk["answering_models_summary"] = v["summary"].get("models", {}).get("answering")
        cost["arms"][key] = blk
        for c in raw:
            c = dict(c)
            c["arm_key"] = key
            c["counted_in_metrics"] = c.get("unit") in {x["unit"] for x in ck}
            all_calls_out.append(c)

    # batch vs single on identical LLM-routed subset
    if "single" in data and "batch_25" in data:
        ids = {k: {t["id"] for t in data[k]["run"]["threads"] if t.get("observed_path") == "llm"} for k in ("single", "batch_25")}
        ident = ids["single"] == ids["batch_25"]
        red = {"llm_routed_thread_set_identical": ident, "n_llm_routed_threads_single": len(ids["single"]),
               "n_llm_routed_threads_batch": len(ids["batch_25"])}
        for bk in ("batch_25", "batch_10", "batch_50"):
            if bk not in data:
                continue
            s, b = cost["arms"]["single"], cost["arms"][bk]
            sp, bp = s["per_100_llm_routed_threads"], b["per_100_llm_routed_threads"]
            def rr(x, y):
                return round(100 * (1 - y / x), 2) if x else None
            red[bk] = {
                "n_llm_routed_thread_runs": [s["n_llm_routed_thread_runs"], b["n_llm_routed_thread_runs"]],
                "per_100_llm_routed_threads_single": sp, "per_100_llm_routed_threads_batch": bp,
                "reduction_pct_calls": rr(sp["calls"], bp["calls"]),
                "reduction_pct_total_tokens": rr(sp["tokens"], bp["tokens"]),
                "reduction_pct_input_tokens": rr(s["input_tokens"] / s["n_llm_routed_thread_runs"], b["input_tokens"] / b["n_llm_routed_thread_runs"]),
                "reduction_pct_output_tokens": rr(s["output_tokens"] / s["n_llm_routed_thread_runs"], b["output_tokens"] / b["n_llm_routed_thread_runs"]),
                "reduction_pct_usd": rr(sp["computed_cost_usd"], bp["computed_cost_usd"]),
                "reduction_pct_wall_clock": rr(sp["wall_s"], bp["wall_s"]),
                "reduction_pct_usd_per_repeat_range": None,
            }
            if "per_repeat" in s and "per_repeat" in b and len(b["per_repeat"]) > 1:
                rs = []
                for r in b["per_repeat"]:
                    if r in s["per_repeat"]:
                        rs.append(round(100 * (1 - b["per_repeat"][r]["per_100_llm_routed_threads"]["computed_cost_usd"]
                                               / s["per_repeat"][r]["per_100_llm_routed_threads"]["computed_cost_usd"]), 2))
                red[bk]["reduction_pct_usd_per_repeat_range"] = {"min": min(rs), "max": max(rs)}
        cost["batch_vs_single_on_identical_llm_routed_subset"] = red
    if "naive_single" in data and "single" in data:
        n, s = cost["arms"]["naive_single"], cost["arms"]["single"]
        cost["heuristics_vs_naive"] = {
            "calls_per_100_threads": [n["per_100_threads"]["calls"], s["per_100_threads"]["calls"]],
            "usd_per_100_threads": [n["per_100_threads"]["computed_cost_usd"], s["per_100_threads"]["computed_cost_usd"]],
            "call_reduction_pct": round(100 * (1 - s["per_100_threads"]["calls"] / n["per_100_threads"]["calls"]), 2),
            "usd_reduction_pct": round(100 * (1 - s["per_100_threads"]["computed_cost_usd"] / n["per_100_threads"]["computed_cost_usd"]), 2),
        }
    any_th = next(iter(data.values()))["run"]["threads"] if data else []
    base = {t["id"]: t for t in any_th}
    mix = Counter(t["expected_path"] for t in base.values())
    cost["dataset_mix"] = {"n_threads": len(base), "expected_path_counts": dict(mix),
                           "heuristic_share_pct": round(100 * sum(c for p, c in mix.items() if p != "llm") / len(base), 2),
                           "llm_share_pct": round(100 * mix["llm"] / len(base), 2),
                           "note": "Heuristic share is a property of this synthetic dataset's mix (built to include ~26% no-reply/replied/draft threads), not of real inboxes."}
    if "single" in data:
        cost["heuristic_resolution"] = {
            "single_arm_observed_heuristic_pct": cost["arms"]["single"]["heuristic_resolution_pct_of_threads"],
            "routing_path_agreement_single": M.routing(data["single"]["run"]["threads"])["path_agreement"],
            "stated_with_dataset_mix": cost["dataset_mix"]}
    cost["total_spend"] = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in total.items()}
    cost["total_spend"]["note"] = "All provider calls in every run dir (incl. preflight, orphan and failed attempts). computed_usd uses pricing.json; recorded_usd is what litellm reported."
    cost["total_spend"]["budget_usd"] = 2.0
    (OUT / "triage_cost.json").write_text(json.dumps(cost, indent=2), encoding="utf-8")

    with open(OUT / "triage_calls.jsonl", "w", encoding="utf-8") as f:
        for c in all_calls_out:
            f.write(json.dumps(c) + "\n")
    print("wrote triage_quality.json, triage_cost.json, triage_calls.jsonl (%d calls)" % len(all_calls_out))


if __name__ == "__main__":
    main()
