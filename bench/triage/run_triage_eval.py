#!/usr/bin/env python3
"""Triage eval runner: drives the REAL ai-engine triage pipelines against the bench Postgres.

Run with cwd=ai-engine after `source bench/scripts/env.sh` (see bench/triage/README.md):

    "$BENCH_PY" ../bench/triage/run_triage_eval.py --arm single --dataset bench/data/fixture_10.jsonl \
        --repeat 1 --limit 10 --max-llm-calls 50 --out bench/results/triage_dev/single_fixture

Relative --dataset/--out paths are resolved against the repo root (not the cwd).

Arms
  naive_single : Pipeline([LoadThreadStage, LLMTriageStage, SaveTriageResultStage]) with _is_noreply patched
                 to False, i.e. every thread goes to the LLM (no heuristic stages at all).
  single       : create_triage_pipeline()            (per-thread; heuristics: replied, draft, no-reply)
  batch        : create_batch_triage_pipeline()      (chunks of --batch-size threads of ONE persona/user,
                                                      shuffled per repeat with --seed; heuristics, then 1 LLM
                                                      call per chunk for the remaining threads)

Output dir (see metrics.py): threads.jsonl, calls.jsonl, checkpoint.jsonl, run_config.json, summary.json.
Re-running the same command resumes (completed units are skipped); --fresh wipes the out dir first.

Exit codes: 0 ok | 2 invalid rate above --max-invalid-rate | 3 --max-llm-calls reached (progress saved)
            4 mock fallback detected (pre-flight failure or --max-mock-events exceeded) | 1 other error
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import shutil
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ai-engine"), str(ROOT)]

from bench.triage import instrument, metrics, seed as seedmod  # noqa: E402
from bench.triage.instrument import BudgetExceeded, MockFallbackTriggered  # noqa: E402

ARMS = ("naive_single", "single", "batch")
VALID_LABELS = {"reply_needed", "already_replied", "draft_in_progress", "promotions", "info", "junk"}
EXIT_OK, EXIT_ERR, EXIT_INVALID, EXIT_BUDGET, EXIT_MOCK = 0, 1, 2, 3, 4


# ------------------------------------------------------------------ helpers
def resolve(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else ROOT / path


def git_info() -> dict:
    def run(*a):
        try:
            return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception:
            return ""
    return {"git_sha": run("rev-parse", "HEAD"), "git_branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "git_dirty": bool(run("status", "--porcelain", "--untracked-files=no"))}


def append_jsonl(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    with open(path, "rb") as f:
        return sum(1 for _ in f)


def observed_path(res: dict | None) -> str:
    if not res:
        return "none"
    if res.get("method") == "llm":
        return "llm"
    if res.get("method") == "heuristic":
        r = (res.get("reasoning") or "").lower()
        if "no-reply" in r:
            return "heuristic_noreply"
        if "replied after" in r:
            return "heuristic_replied"
        if "draft" in r:
            return "heuristic_draft"
        return "heuristic_other"
    return res.get("method") or "none"


def parse_raw_labels(call_text: str | None, batch: bool) -> dict | str | None:
    """Raw label(s) as the model emitted them (before the pipeline's invalid->fallback rewrite)."""
    if not call_text:
        return None
    try:
        obj = json.loads(call_text)
    except Exception:
        return None
    if not batch:
        return obj.get("classification") if isinstance(obj, dict) else None
    out = {}
    for item in (obj.get("results") or []) if isinstance(obj, dict) else []:
        if isinstance(item, dict) and item.get("thread_index") is not None:
            out[item["thread_index"]] = item.get("classification")
    return out


def take_unit_calls(unit: str) -> list[dict]:
    rec = instrument.REC
    mine = [c for c in rec.calls if c.get("unit") == unit]
    rec.calls = [c for c in rec.calls if c.get("unit") != unit]
    return mine


def build_batch_units(records: list[dict], repeat: int, batch_size: int, seed: int) -> list[tuple[str, list[dict]]]:
    by_p: dict[str, list[dict]] = {}
    for r in records:
        by_p.setdefault(r["persona_id"], []).append(r)
    units = []
    for pid, recs in by_p.items():
        recs = list(recs)
        random.Random(f"{seed}:{repeat}:{pid}").shuffle(recs)
        for ci, i in enumerate(range(0, len(recs), batch_size)):
            units.append((f"r{repeat}|{pid}|c{ci}", recs[i:i + batch_size]))
    return units


# ------------------------------------------------------------------ DB helpers
async def clear_results(thread_ids: list[str]) -> None:
    from sqlalchemy import text, bindparam
    from src.config.database import get_engine
    stmt = text("DELETE FROM triage_results WHERE thread_id IN :ids").bindparams(bindparam("ids", expanding=True))
    async with get_engine().begin() as conn:
        await conn.execute(stmt, {"ids": [uuid.UUID(t) for t in thread_ids]})


async def persisted(thread_ids: list[str]) -> dict[str, dict]:
    from sqlalchemy import text, bindparam
    from src.config.database import get_engine
    stmt = text("SELECT thread_id::text, classification, method, llm_metadata->>'model' "
                "FROM triage_results WHERE thread_id IN :ids").bindparams(bindparam("ids", expanding=True))
    async with get_engine().connect() as conn:
        rows = (await conn.execute(stmt, {"ids": [uuid.UUID(t) for t in thread_ids]})).all()
    return {r[0]: {"classification": r[1], "method": r[2], "model": r[3]} for r in rows}


# ------------------------------------------------------------------ per-thread validation
def make_thread_record(arm, repeat, unit, rec, res, pers, raw_label, unit_mock_events, pipeline_errors) -> dict:
    reasons: list[str] = []
    pred = res.get("classification") if res else None
    method = res.get("method") if res else "none"
    reasoning = (res.get("reasoning") or "") if res else ""
    meta = (res.get("llm_metadata") or {}) if res else {}
    omitted = method == "llm" and reasoning == "Missing from LLM response"

    if pipeline_errors:
        reasons.append("pipeline_error")
    if res is None:
        reasons.append("no_result")
    if method in ("llm_error", "error"):
        reasons.append(method)
    if unit_mock_events:
        reasons.append("mock_fallback_triggered")
    if method == "llm":
        if not meta or meta.get("model") in (None, "mock_fallback"):
            reasons.append("mock_or_missing_model")
        elif int(meta.get("input_tokens") or 0) <= 0:
            reasons.append("zero_input_tokens")
        if omitted:
            reasons.append("omitted_from_batch_response")
        if reasoning.startswith("Failed to parse LLM response"):
            reasons.append("parse_error")
        if raw_label is not None and raw_label not in VALID_LABELS:
            reasons.append("invalid_label")
        if raw_label is None and not omitted and "parse_error" not in reasons:
            reasons.append("raw_label_unavailable")
    if pers is None:
        reasons.append("not_persisted")
    elif pred is not None and (pers["classification"] != pred or pers["method"] != method):
        reasons.append("persist_mismatch")
    return {
        "arm": arm, "repeat": repeat, "unit": unit, "id": rec["id"], "persona_id": rec["persona_id"],
        "gold_label": rec["gold_label"], "expected_path": rec["expected_path"], "difficulty": rec["difficulty"],
        "pred": pred, "method": method, "confidence": res.get("confidence") if res else None,
        "reasoning": reasoning[:200], "model": meta.get("model") if meta else None,
        "observed_path": observed_path(res), "raw_label": raw_label, "omitted": omitted,
        "persisted_pred": pers["classification"] if pers else None,
        "valid": not reasons, "invalid_reasons": reasons, "pipeline_errors": pipeline_errors[:3],
    }


# ------------------------------------------------------------------ unit runners
async def run_single_unit(arm, repeat, rec, pipeline, seeded) -> tuple[str, list[dict]]:
    from src.pipelines.base import PipelineContext
    unit = f"{arm}|r{repeat}|{rec['id']}"
    instrument.CURRENT_UNIT.set(unit)
    tid = seeded["thread_ids"][rec["id"]]
    await clear_results([tid])
    ctx = PipelineContext(correlation_id=unit, user_id=uuid.UUID(seeded["user_ids"][rec["persona_id"]]),
                          thread_id=uuid.UUID(tid), data={})
    ctx = await pipeline.execute(ctx)
    calls = take_unit_calls(unit)
    ok = [c for c in calls if c.get("ok")]
    raw = parse_raw_labels(ok[-1].get("response_text") if ok else None, batch=False)
    pers = (await persisted([tid])).get(tid)
    mocks = sum(c.get("role") == "mock" for c in calls)
    th = make_thread_record(arm, repeat, unit, rec, ctx.data.get("triage_result"), pers, raw, mocks, ctx.errors)
    return unit, [th], calls


async def run_batch_unit(arm, repeat, unit_suffix, recs, pipeline, seeded) -> tuple[str, list[dict]]:
    from src.pipelines.base import PipelineContext
    unit = f"{arm}|{unit_suffix}"
    instrument.CURRENT_UNIT.set(unit)
    tids = [seeded["thread_ids"][r["id"]] for r in recs]
    await clear_results(tids)
    ctx = PipelineContext(correlation_id=unit, user_id=uuid.UUID(seeded["user_ids"][recs[0]["persona_id"]]),
                          thread_id=uuid.UUID(tids[0]), data={"thread_ids": tids})
    ctx = await pipeline.execute(ctx)
    calls = take_unit_calls(unit)
    ok = [c for c in calls if c.get("ok")]
    raw_map = parse_raw_labels(ok[-1].get("response_text") if ok else None, batch=True) or {}
    results = ctx.data.get("batch_triage_results") or []
    by_tid = {r["thread_id"]: r for r in results}
    # seq index used in the prompt = order among the method=="llm" results (omitted ones keep method "llm")
    seq_of = {}
    for i, r in enumerate([r for r in results if r.get("method") == "llm"]):
        seq_of[r["thread_id"]] = i
    pers_all = await persisted(tids)
    mocks = sum(c.get("role") == "mock" for c in calls)
    ths = []
    for rec, tid in zip(recs, tids):
        res = by_tid.get(tid)
        raw = raw_map.get(seq_of[tid]) if tid in seq_of else None
        ths.append(make_thread_record(arm, repeat, unit, rec, res, pers_all.get(tid), raw, mocks, ctx.errors))
    return unit, ths, calls


# ------------------------------------------------------------------ main run
async def preflight(rec: instrument.Recorder, out: Path) -> dict:
    from src.infrastructure.llm.llm_service import LLMService
    instrument.CURRENT_UNIT.set("preflight")
    svc = LLMService()
    info = {"configured_primary": svc.primary_model, "configured_fallback": svc.fallback_model}
    try:
        text, m = await svc.generate("You are a connectivity check.", "Reply with the single word OK.")
    finally:
        append_jsonl(out / "calls.jsonl", rec.drain())
    if m.get("model") == "mock_fallback" or not m.get("input_tokens"):
        raise MockFallbackTriggered("pre-flight returned mock/zero-token answer")
    info.update(answered_model=m["model"], input_tokens=m["input_tokens"], output_tokens=m["output_tokens"])
    return info


async def amain(args) -> int:
    from src.config.database import dispose_engine
    t_start = time.perf_counter()
    out = resolve(args.out)
    dataset = resolve(args.dataset)
    if not dataset.exists():
        print(f"ERROR: dataset not found: {dataset}", file=sys.stderr)
        return EXIT_ERR
    records = seedmod.load_dataset(dataset, args.limit)
    ds_sha = seedmod.sha256_file(dataset)

    config = {"arm": args.arm, "batch_size": args.batch_size, "repeat": args.repeat, "limit": args.limit,
              "seed": args.seed, "dataset": str(dataset), "dataset_sha256": ds_sha, "n_threads": len(records),
              "concurrency": args.concurrency}
    if args.fresh and out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    cfg_path = out / "run_config.json"
    if cfg_path.exists():
        old = json.loads(cfg_path.read_text(encoding="utf-8"))
        keys = ("arm", "batch_size", "repeat", "limit", "seed", "dataset_sha256")
        if any(old.get(k) != config.get(k) for k in keys):
            print(f"ERROR: {out} holds a run with a different config; use --fresh or another --out.\n"
                  f"  existing: { {k: old.get(k) for k in keys} }\n  requested: { {k: config.get(k) for k in keys} }",
                  file=sys.stderr)
            return EXIT_ERR
    else:
        cfg_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    instrument.quiet_logging()
    rec = instrument.Recorder(max_calls=args.max_llm_calls, retries_429=args.retries_429,
                              initial_calls=count_lines(out / "calls.jsonl"))
    instrument.install(rec)
    if args.arm == "naive_single":
        instrument.patch_noreply_off()

    status, exit_code, pf = "complete", EXIT_OK, {}
    try:
        try:
            pf = await preflight(rec, out)
            print(f"preflight OK: answered by {pf['answered_model']} "
                  f"(configured primary={pf['configured_primary']}, fallback={pf['configured_fallback']}; "
                  f"{pf['input_tokens']} in / {pf['output_tokens']} out tokens)")
        except MockFallbackTriggered as e:
            print(f"MOCK-DETECTED: pre-flight LLM call fell through to the mock fallback ({e}). Aborting; "
                  f"check LLM_PRIMARY_MODEL/LLM_FALLBACK_MODEL and the provider key.", file=sys.stderr)
            return EXIT_MOCK
        except BudgetExceeded as e:
            print(f"BUDGET: {e}", file=sys.stderr)
            return EXIT_BUDGET

        seeded = await seedmod.seed(records)
        print(f"seeded: {seeded['users']} users, {seeded['threads']} threads, {seeded['messages']} messages")

        done = {c["unit"] for c in metrics._read_jsonl(out / "checkpoint.jsonl")}
        from src.pipelines.triage_pipeline import create_triage_pipeline, create_batch_triage_pipeline
        from src.pipelines.base import Pipeline
        from src.pipelines import triage_pipeline as tp
        if args.arm == "single":
            pipeline = create_triage_pipeline()
        elif args.arm == "naive_single":
            pipeline = Pipeline("naive_triage", [tp.LoadThreadStage(), tp.LLMTriageStage(), tp.SaveTriageResultStage()])
        else:
            pipeline = create_batch_triage_pipeline()

        jobs = []   # (unit_key, coroutine factory)
        for rp in range(args.repeat):
            if args.arm == "batch":
                for suffix, recs in build_batch_units(records, rp, args.batch_size, args.seed):
                    key = f"{args.arm}|{suffix}"
                    if key not in done:
                        jobs.append((key, lambda rp=rp, s=suffix, rs=recs: run_batch_unit(args.arm, rp, s, rs, pipeline, seeded)))
            else:
                for r in records:
                    key = f"{args.arm}|r{rp}|{r['id']}"
                    if key not in done:
                        jobs.append((key, lambda rp=rp, r=r: run_single_unit(args.arm, rp, r, pipeline, seeded)))
        print(f"units: {len(jobs)} to run, {len(done)} already done (arm={args.arm}, repeat={args.repeat})")

        sem = asyncio.Semaphore(args.concurrency)
        stop = {"flag": None}

        async def worker(key, factory):
            async with sem:
                if stop["flag"]:
                    return
                if rec.total_calls >= rec.max_calls:
                    stop["flag"] = "budget"
                    return
                t0 = time.perf_counter()
                try:
                    unit, ths, calls = await factory()
                except BudgetExceeded:
                    stop["flag"] = "budget"
                    return
                wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                append_jsonl(out / "calls.jsonl", calls)
                append_jsonl(out / "threads.jsonl", ths)
                append_jsonl(out / "checkpoint.jsonl", [{"unit": unit, "n_threads": len(ths), "wall_ms": wall_ms,
                                                        "n_calls": len(calls)}])
                if rec.mock_events >= args.max_mock_events:
                    stop["flag"] = "mock"

        await asyncio.gather(*(worker(k, f) for k, f in jobs))
        if stop["flag"] == "budget":
            status, exit_code = "partial_budget_reached", EXIT_BUDGET
            print(f"BUDGET: --max-llm-calls {args.max_llm_calls} reached; progress saved, re-run to resume.",
                  file=sys.stderr)
        elif stop["flag"] == "mock":
            status, exit_code = "aborted_mock_detected", EXIT_MOCK
            print(f"MOCK-DETECTED: {rec.mock_events} mock-fallback events (>= {args.max_mock_events}); aborted.",
                  file=sys.stderr)
    finally:
        append_jsonl(out / "calls.jsonl", rec.drain())   # orphan/partial-unit calls (ignored by metrics)
        await dispose_engine()

    # ---- summary
    m = metrics.compute(out, n_boot=args.n_boot)
    all_calls = metrics._read_jsonl(out / "calls.jsonl")
    prov_all = [c for c in all_calls if c.get("role") in ("primary", "fallback")]
    n_expected = len(records) * args.repeat
    inv = m["validity"]
    if status == "complete" and inv["invalid_rate"] > args.max_invalid_rate:
        status, exit_code = "failed_invalid_rate", EXIT_INVALID
        mock_n = sum(c.get("role") == "mock" for c in all_calls)
        tag = "MOCK-DETECTED: " if mock_n else ""
        print(f"{tag}FAILED: invalid rate {inv['invalid_rate']:.2%} > {args.max_invalid_rate:.2%} "
              f"({inv['invalid']} threads; reasons={inv['reasons']})", file=sys.stderr)
    summary = {
        "status": status, "exit_code": exit_code, "arm": args.arm, "args": vars(args),
        **git_info(), "dataset": str(dataset), "dataset_sha256": ds_sha, "n_dataset_threads": len(records),
        "thread_runs_completed": m["n_thread_runs"], "thread_runs_expected": n_expected,
        "models": {"configured_primary": pf.get("configured_primary") or os.environ.get("LLM_PRIMARY_MODEL"),
                   "configured_fallback": pf.get("configured_fallback") or os.environ.get("LLM_FALLBACK_MODEL"),
                   "answering": m["cost_efficiency"]["answering_models"]},
        "llm_calls": {
            "run_total_incl_preflight_and_orphans": len(prov_all),
            "primary": sum(c["role"] == "primary" for c in prov_all),
            "fallback": sum(c["role"] == "fallback" for c in prov_all),
            "failed": sum(not c.get("ok") for c in prov_all),
            "mock_events": sum(c.get("role") == "mock" for c in all_calls),
            "counted_in_metrics": m["cost_efficiency"]["provider_attempts"],
            "counted_primary": m["cost_efficiency"]["calls_primary"],
            "counted_fallback": m["cost_efficiency"]["calls_fallback"],
            "max_llm_calls": args.max_llm_calls},
        "elapsed_s_this_invocation": round(time.perf_counter() - t_start, 2),
        "metrics": m,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    q = m["quality"]["overall"]
    ce = m["cost_efficiency"]
    print(f"[{args.arm}] status={status} thread_runs={m['n_thread_runs']}/{n_expected} "
          f"acc={q.get('accuracy')} macroF1={q.get('macro_f1')} invalid={inv['invalid']} "
          f"calls(primary/fallback)={ce['calls_primary']}/{ce['calls_fallback']} "
          f"tokens={ce['input_tokens']}+{ce['output_tokens']} -> {out / 'summary.json'}")
    return exit_code


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arm", required=True, choices=ARMS)
    ap.add_argument("--dataset", default="bench/data/triage_gold_v1.jsonl")
    ap.add_argument("--batch-size", type=int, default=25)
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--max-llm-calls", type=int, default=2500, help="hard cap on provider attempts (cumulative over resumes)")
    ap.add_argument("--limit", type=int, default=None, help="use only the first N dataset records")
    ap.add_argument("--out", help="run directory (default bench/results/triage/<arm>_<dataset stem>[_nLIMIT])")
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0, help="batch chunk shuffle seed")
    ap.add_argument("--retries-429", type=int, default=3)
    ap.add_argument("--max-mock-events", type=int, default=5)
    ap.add_argument("--max-invalid-rate", type=float, default=0.02)
    ap.add_argument("--n-boot", type=int, default=1000)
    ap.add_argument("--fresh", action="store_true", help="delete the out dir first (no resume)")
    a = ap.parse_args(argv)
    if not a.out:
        stem = Path(a.dataset).stem + (f"_n{a.limit}" if a.limit else "")
        a.out = f"bench/results/triage/{a.arm}_{stem}"
    return a


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return asyncio.run(amain(args))
    except KeyboardInterrupt:
        print("interrupted; progress saved (re-run to resume)", file=sys.stderr)
        return EXIT_ERR
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERR


if __name__ == "__main__":
    sys.exit(main())
