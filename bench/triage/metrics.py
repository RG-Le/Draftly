"""Metrics for the triage eval. Reads a run directory written by run_triage_eval.py.

Run dir layout:
    threads.jsonl     one record per (arm, repeat, thread); only units listed in checkpoint.jsonl count
    calls.jsonl       one record per provider attempt (primary/fallback/mock), tagged with its unit
    checkpoint.jsonl  one line per completed unit (written LAST, so partial units are ignored on resume)

CLI:
    python bench/triage/metrics.py RUN_DIR [RUN_DIR2 ...] [--out metrics.json]
Prints/writes JSON; with >1 run dirs also adds a paired comparison between the first and each other.

Definitions
  * accuracy / macro-F1 are over ALL thread-runs (invalid threads count as wrong; a missing prediction is
    the pseudo-label "__none__"). Macro-F1 averages over labels that occur in the slice's gold labels.
  * 95% CIs: 1,000-sample percentile bootstrap, clustered by thread id (all repeats of a thread are
    resampled together), seed 0.
  * slices: overall, llm_path / heuristic_path (by gold expected_path), easy / hard, per expected_path,
    per gold label.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

LABELS = ["reply_needed", "already_replied", "draft_in_progress", "promotions", "info", "junk"]
NONE = "__none__"
PRICING_PATH = Path(__file__).resolve().parents[1] / "config" / "pricing.json"


# ---------------------------------------------------------------- reading
def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def read_run(run_dir: str | Path) -> dict:
    d = Path(run_dir)
    ckpt = _read_jsonl(d / "checkpoint.jsonl")
    done = {c["unit"] for c in ckpt}
    threads = [t for t in _read_jsonl(d / "threads.jsonl") if t["unit"] in done]
    all_calls = _read_jsonl(d / "calls.jsonl")
    calls = [c for c in all_calls if c.get("unit") in done]
    pre = [c for c in all_calls if c.get("unit") == "preflight"]
    return {"threads": threads, "calls": calls, "checkpoint": ckpt, "raw_calls_total": len(all_calls),
            "preflight_calls": len(pre), "orphan_calls": len(all_calls) - len(calls) - len(pre)}


# ---------------------------------------------------------------- classification metrics
def _enc(values, labels):
    idx = {l: i for i, l in enumerate(labels)}
    return np.array([idx.get(v, len(labels) - 1) for v in values])


def _fast_scores(y, p, k, present):
    """accuracy and macro-F1 (over `present` label indexes) from int arrays."""
    acc = float((y == p).mean()) if len(y) else float("nan")
    cm = np.bincount(y * k + p, minlength=k * k).reshape(k, k)
    tp = np.diag(cm).astype(float)
    fp = cm.sum(0) - tp
    fn = cm.sum(1) - tp
    denom = 2 * tp + fp + fn
    f1 = np.where(denom > 0, 2 * tp / np.where(denom == 0, 1, denom), 0.0)
    return acc, float(f1[present].mean()) if len(present) else float("nan")


def _slice_metrics(recs: list[dict], n_boot: int = 1000, seed: int = 0) -> dict:
    from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

    if not recs:
        return {"n": 0}
    gold = [r["gold_label"] for r in recs]
    pred = [r["pred"] if r.get("pred") in LABELS else NONE for r in recs]
    labels = LABELS + [NONE]
    k = len(labels)
    present_labels = [l for l in LABELS if l in set(gold)]
    present = np.array([labels.index(l) for l in present_labels])
    y, p = _enc(gold, labels), _enc(pred, labels)
    acc, mf1 = _fast_scores(y, p, k, present)

    prec, rec, f1, sup = precision_recall_fscore_support(gold, pred, labels=LABELS, zero_division=0)
    per_class = {l: {"precision": round(float(prec[i]), 4), "recall": round(float(rec[i]), 4),
                     "f1": round(float(f1[i]), 4), "support": int(sup[i])} for i, l in enumerate(LABELS)}
    cm_labels = LABELS + ([NONE] if NONE in pred else [])
    cm = confusion_matrix(gold, pred, labels=cm_labels).tolist()

    # cluster bootstrap by thread id
    groups: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(recs):
        groups[r["id"]].append(i)
    gl = [np.array(v) for v in groups.values()]
    rng = np.random.default_rng(seed)
    accs, f1s = [], []
    for _ in range(n_boot):
        pick = rng.integers(0, len(gl), len(gl))
        idx = np.concatenate([gl[j] for j in pick])
        a, f = _fast_scores(y[idx], p[idx], k, present)
        accs.append(a)
        f1s.append(f)
    ci = lambda v: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]  # noqa: E731
    return {
        "n": len(recs), "n_threads": len(groups),
        "accuracy": round(acc, 4), "accuracy_ci95": ci(accs),
        "macro_f1": round(mf1, 4), "macro_f1_ci95": ci(f1s), "macro_f1_labels": present_labels,
        "per_class": per_class, "confusion_matrix": {"labels": cm_labels, "rows_gold_cols_pred": cm},
    }


def quality(threads: list[dict], n_boot: int = 1000) -> dict:
    slices = {
        "overall": threads,
        "llm_path": [t for t in threads if t["expected_path"] == "llm"],
        "heuristic_path": [t for t in threads if t["expected_path"] != "llm"],
        "hard": [t for t in threads if t["difficulty"] == "hard"],
        "easy": [t for t in threads if t["difficulty"] == "easy"],
    }
    for ep in sorted({t["expected_path"] for t in threads}):
        slices[f"expected_path={ep}"] = [t for t in threads if t["expected_path"] == ep]
    out = {name: _slice_metrics(rs, n_boot) for name, rs in slices.items() if rs}
    valid = [t for t in threads if t.get("valid", True)]
    out["overall_valid_only"] = _slice_metrics(valid, n_boot) if valid else {"n": 0}
    # per-repeat accuracy for stability
    byrep = defaultdict(list)
    for t in threads:
        byrep[t["repeat"]].append(t)
    out["per_repeat_accuracy"] = {str(r): round(sum(x["pred"] == x["gold_label"] for x in v) / len(v), 4)
                                  for r, v in sorted(byrep.items())}
    return out


def routing(threads: list[dict]) -> dict:
    """Which stage actually resolved each thread vs the dataset's expected_path (pipeline-structure check)."""
    n = len(threads) or 1
    obs = Counter(t.get("observed_path") for t in threads)
    exp = Counter(t["expected_path"] for t in threads)
    agree = sum(t.get("observed_path") == t["expected_path"] for t in threads)
    return {
        "observed_path_counts": dict(obs), "expected_path_counts": dict(exp),
        "path_agreement": round(agree / n, 4),
        "heuristic_resolution_pct": round(100 * sum(t.get("observed_path") not in ("llm", None) for t in threads) / n, 2),
        "expected_heuristic_pct": round(100 * sum(t["expected_path"] != "llm" for t in threads) / n, 2),
        "path_mismatches": [{"id": t["id"], "repeat": t["repeat"], "expected": t["expected_path"],
                             "observed": t.get("observed_path")}
                            for t in threads if t.get("observed_path") != t["expected_path"]][:50],
    }


def validity(threads: list[dict]) -> dict:
    n = len(threads) or 1
    reasons = Counter(r for t in threads for r in t.get("invalid_reasons", []))
    llm = [t for t in threads if t.get("observed_path") == "llm" or t.get("method", "").startswith("llm")]
    return {
        "invalid": sum(not t.get("valid", True) for t in threads),
        "invalid_rate": round(sum(not t.get("valid", True) for t in threads) / n, 4),
        "omitted": sum(bool(t.get("omitted")) for t in threads),
        "omission_rate_of_llm_routed": round(sum(bool(t.get("omitted")) for t in llm) / (len(llm) or 1), 4),
        "reasons": dict(reasons),
    }


# ---------------------------------------------------------------- cost / efficiency
def load_pricing(path: Path = PRICING_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def price_for(model: str, pricing: dict) -> dict | None:
    """Return {"input":, "output":, "verified":, "source":} per 1M tokens or None if unpriced."""
    via_gateway = model.startswith("openai/")
    key = model[len("openai/"):] if via_gateway else model
    for name, entry in pricing.get("models", {}).items():
        if key in entry.get("match", []) or key == name:
            block = entry.get("openrouter" if via_gateway else "google_list") or {}
            if block.get("input") is None or block.get("output") is None:
                return None
            return {"input": block["input"], "output": block["output"], "verified": block.get("verified"),
                    "source": block.get("source"), "pricing_entry": name}
    return None


def _pct(v, q):
    return round(float(np.percentile(v, q)), 1) if v else None


def efficiency(calls: list[dict], checkpoint: list[dict], n_thread_runs: int, pricing: dict | None = None) -> dict:
    pricing = pricing if pricing is not None else load_pricing()
    prov = [c for c in calls if c.get("role") in ("primary", "fallback")]
    ok = [c for c in prov if c.get("ok")]
    n100 = (n_thread_runs or 1) / 100
    tok_in = sum(c["input_tokens"] for c in ok)
    tok_out = sum(c["output_tokens"] for c in ok)
    computed, unpriced, price_used = 0.0, Counter(), {}
    for c in ok:
        pr = price_for(c["model"], pricing)
        if pr is None:
            unpriced[c["model"]] += 1
            continue
        price_used[c["model"]] = pr
        computed += c["input_tokens"] / 1e6 * pr["input"] + c["output_tokens"] / 1e6 * pr["output"]
    lat = [c["latency_ms"] for c in ok]
    wall = sum(c.get("wall_ms", 0) for c in checkpoint) / 1000
    return {
        "provider_attempts": len(prov),
        "calls_primary": sum(c["role"] == "primary" for c in prov),
        "calls_fallback": sum(c["role"] == "fallback" for c in prov),
        "calls_ok": len(ok), "calls_failed": len(prov) - len(ok),
        "calls_retried_429": sum(c.get("retry", 0) > 0 for c in prov),
        "ok_by_role": dict(Counter(c["role"] for c in ok)),
        "answering_models": dict(Counter(c["model"] for c in ok)),
        "mock_events": sum(c.get("role") == "mock" for c in calls),
        "input_tokens": tok_in, "output_tokens": tok_out,
        "recorded_cost_usd": round(sum(c["recorded_cost"] for c in ok), 6),
        "computed_cost_usd": round(computed, 6),
        "unpriced_calls_by_model": dict(unpriced),
        "price_used_per_1M": price_used,
        "per_100_thread_runs": {
            "calls": round(len(prov) / n100, 2), "tokens": round((tok_in + tok_out) / n100, 1),
            "computed_cost_usd": round(computed / n100, 6), "wall_s_unit_sum": round(wall / n100, 2)},
        "call_latency_ms": {"mean": round(float(np.mean(lat)), 1) if lat else None,
                            "p50": _pct(lat, 50), "p95": _pct(lat, 95)},
        "wall_s_unit_sum": round(wall, 2),
        "note": "wall_s_unit_sum is the sum of per-unit wall times (== elapsed when --concurrency 1).",
    }


# ---------------------------------------------------------------- paired comparison
def compare(a: list[dict], b: list[dict], n_boot: int = 1000, seed: int = 0) -> dict:
    ka = {(t["id"], t["repeat"]): t for t in a}
    kb = {(t["id"], t["repeat"]): t for t in b}
    keys = sorted(set(ka) & set(kb))
    out = {}
    for name, sel in (("all", lambda t: True), ("llm_routed", lambda t: t["expected_path"] == "llm")):
        ks = [k for k in keys if sel(ka[k])]
        if not ks:
            continue
        ca = np.array([ka[k]["pred"] == ka[k]["gold_label"] for k in ks], dtype=float)
        cb = np.array([kb[k]["pred"] == kb[k]["gold_label"] for k in ks], dtype=float)
        same = np.mean([ka[k]["pred"] == kb[k]["pred"] for k in ks])
        groups = defaultdict(list)
        for i, k in enumerate(ks):
            groups[k[0]].append(i)
        gl = [np.array(v) for v in groups.values()]
        rng = np.random.default_rng(seed)
        diffs = []
        for _ in range(n_boot):
            idx = np.concatenate([gl[j] for j in rng.integers(0, len(gl), len(gl))])
            diffs.append(cb[idx].mean() - ca[idx].mean())
        out[name] = {
            "n_pairs": len(ks), "acc_a": round(float(ca.mean()), 4), "acc_b": round(float(cb.mean()), 4),
            "acc_diff_b_minus_a": round(float(cb.mean() - ca.mean()), 4),
            "acc_diff_ci95": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)],
            "prediction_agreement": round(float(same), 4),
            "a_right_b_wrong": int(((ca == 1) & (cb == 0)).sum()), "a_wrong_b_right": int(((ca == 0) & (cb == 1)).sum()),
        }
    return out


# ---------------------------------------------------------------- entry
def compute(run_dir: str | Path, n_boot: int = 1000) -> dict:
    run = read_run(run_dir)
    th = run["threads"]
    return {
        "run_dir": str(run_dir), "n_thread_runs": len(th), "n_unique_threads": len({t["id"] for t in th}),
        "quality": quality(th, n_boot), "routing": routing(th), "validity": validity(th),
        "cost_efficiency": efficiency(run["calls"], run["checkpoint"], len(th)),
        "raw_calls_total_incl_preflight_and_orphans": run["raw_calls_total"],
        "preflight_calls_excluded": run["preflight_calls"], "orphan_calls_ignored": run["orphan_calls"],
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--n-boot", type=int, default=1000)
    a = ap.parse_args(argv)
    res = {"runs": [compute(d, a.n_boot) for d in a.run_dirs]}
    if len(a.run_dirs) > 1:
        base = read_run(a.run_dirs[0])["threads"]
        res["paired_vs_first"] = {d: compare(base, read_run(d)["threads"], a.n_boot) for d in a.run_dirs[1:]}
    txt = json.dumps(res, indent=2)
    if a.out:
        Path(a.out).write_text(txt, encoding="utf-8")
    else:
        print(txt)


if __name__ == "__main__":
    sys.exit(main())
