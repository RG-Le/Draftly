#!/usr/bin/env python3
"""WP11 generation runner: drives the REAL profile and draft pipelines against the bench Postgres.

Run with cwd=ai-engine after `source bench/scripts/env.sh`:

    "$BENCH_PY" ../bench/drafts/run_draft_eval.py --max-llm-calls 300 --out bench/results/drafts

Phases (all in one process, checkpointed so a re-run resumes):
  0. verify frozen dataset hashes against bench/drafts/data/MANIFEST.json (abort on mismatch)
  1. pre-flight LLM call (abort if the mock answers)
  2. seed users + the 8 sent-email samples per persona; run create_profile_pipeline() once per persona
  3. seed the 48 eval threads; run create_draft_pipeline() per thread          -> arm "profile"
  4. delete the 4 profile rows; run create_draft_pipeline() per thread again   -> arm "no_profile" (control)

Output (relative paths resolve against repo root): drafts.jsonl, profiles.jsonl, calls.jsonl, checkpoint.jsonl,
run_config.json, summary.json.  Exit: 0 ok | 3 call budget reached | 4 mock fallback detected | 1 error.
Instrumentation (call log, 429 backoff, mock detection, call cap) is bench/triage/instrument.py, unmodified.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ai-engine"), str(ROOT)]

from bench.triage import instrument, metrics  # noqa: E402
from bench.triage.instrument import BudgetExceeded, MockFallbackTriggered  # noqa: E402
from bench.triage.run_triage_eval import append_jsonl, count_lines, git_info, preflight, take_unit_calls  # noqa: E402
from bench.drafts import seed as dseed  # noqa: E402

DATA = ROOT / "bench" / "drafts" / "data"
EXIT_OK, EXIT_ERR, EXIT_BUDGET, EXIT_MOCK = 0, 1, 3, 4
UNIT_TIMEOUT_S = 240


def resolve(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else ROOT / path


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_manifest() -> dict:
    man = json.loads((DATA / "MANIFEST.json").read_text(encoding="utf-8"))
    for name, want in man["files"].items():
        got = sha256_file(DATA / name)
        if got != want:
            raise SystemExit(f"FROZEN DATA CHANGED: {name} sha256 {got} != manifest {want}. Refusing to run.")
    return man


async def run_profile(pid: str, user_id: str, pipeline) -> dict:
    from src.pipelines.base import PipelineContext
    unit = f"profile|{pid}"
    instrument.CURRENT_UNIT.set(unit)
    t0 = time.perf_counter()
    ctx = PipelineContext(correlation_id=unit, user_id=uuid.UUID(user_id), thread_id=uuid.uuid4(), data={})
    ctx = await asyncio.wait_for(pipeline.execute(ctx), UNIT_TIMEOUT_S)
    wall = round((time.perf_counter() - t0) * 1000, 1)
    calls = take_unit_calls(unit)
    prof = ctx.data.get("profile")
    reasons = []
    if ctx.errors:
        reasons.append("pipeline_error")
    if not prof:
        reasons.append("no_profile")
    if ctx.data.get("is_cold_start"):
        reasons.append("cold_start_default_profile_used")
    if any(c.get("role") == "mock" for c in calls):
        reasons.append("mock_fallback_triggered")
    rec = {"unit": unit, "persona_id": pid, "profile": prof, "n_sample_emails": len(ctx.data.get("sent_messages", [])),
           "is_cold_start": bool(ctx.data.get("is_cold_start")), "usage": ctx.usage.to_dict(), "wall_ms": wall,
           "errors": ctx.errors, "valid": not reasons, "invalid_reasons": reasons}
    return rec, calls


async def run_draft(arm: str, rec: dict, seeded: dict, pipeline) -> tuple[dict, list[dict]]:
    from src.pipelines.base import PipelineContext
    unit = f"draft|{arm}|{rec['id']}"
    instrument.CURRENT_UNIT.set(unit)
    t0 = time.perf_counter()
    ctx = PipelineContext(correlation_id=unit, user_id=uuid.UUID(seeded["user_ids"][rec["persona_id"]]),
                          thread_id=uuid.UUID(seeded["thread_ids"][rec["id"]]), data={})
    ctx = await asyncio.wait_for(pipeline.execute(ctx), UNIT_TIMEOUT_S)
    wall = round((time.perf_counter() - t0) * 1000, 1)
    calls = take_unit_calls(unit)
    content = ctx.data.get("draft_content")
    meta = ctx.data.get("llm_metadata") or {}
    reasons = []
    if ctx.errors:
        reasons.append("pipeline_error")
    if any(c.get("role") == "mock" for c in calls) or meta.get("model") == "mock_fallback":
        reasons.append("mock_fallback_triggered")
    if ctx.data.get("no_reply_needed"):
        reasons.append("model_said_NO_REPLY_NEEDED")
    elif content is None:
        reasons.append("no_draft_content")
    out = {"unit": unit, "arm": arm, "id": rec["id"], "persona_id": rec["persona_id"], "draft": content,
           "no_reply_needed": bool(ctx.data.get("no_reply_needed")), "model": meta.get("model"),
           "usage": ctx.usage.to_dict(), "wall_ms": wall, "errors": ctx.errors, "valid": not reasons,
           "invalid_reasons": reasons, "persona_context": ctx.data.get("persona_context")}
    return out, calls


async def amain(args) -> int:
    from src.config.database import dispose_engine, get_engine
    from sqlalchemy import text
    t_start = time.perf_counter()
    man = verify_manifest()
    out = resolve(args.out)
    if args.fresh and out.exists():
        import shutil
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    ds = dseed.load_dataset()
    config = {"dataset_manifest": man["files"], "max_llm_calls": args.max_llm_calls, "arms": args.arms.split(","),
              "subset": args.subset}
    cfg = out / "run_config.json"
    resume = cfg.exists() and (out / "checkpoint.jsonl").exists()
    if resume and json.loads(cfg.read_text())["dataset_manifest"] != man["files"]:
        print("ERROR: out dir holds a run on different data; use --fresh", file=sys.stderr)
        return EXIT_ERR
    cfg.write_text(json.dumps(config, indent=2), encoding="utf-8")

    instrument.quiet_logging()
    rec = instrument.Recorder(max_calls=args.max_llm_calls, retries_429=3,
                              initial_calls=count_lines(out / "calls.jsonl"))
    instrument.install(rec)

    status, code, pf = "complete", EXIT_OK, {}
    try:
        try:
            pf = await preflight(rec, out)
            print(f"preflight OK: answered by {pf['answered_model']} (configured primary={pf['configured_primary']}, "
                  f"fallback={pf['configured_fallback']})")
        except MockFallbackTriggered as e:
            print(f"MOCK-DETECTED: pre-flight fell through to the mock ({e}). Aborting.", file=sys.stderr)
            return EXIT_MOCK
        except BudgetExceeded as e:
            print(f"BUDGET: {e}", file=sys.stderr)
            return EXIT_BUDGET

        from src.pipelines.profile_pipeline import create_profile_pipeline
        from src.pipelines.draft_pipeline import create_draft_pipeline
        from src.infrastructure.llm.prompt_manager import PromptManager, _FALLBACK_PROMPTS
        from src.pipelines.draft_pipeline import DRAFT_PROMPT_NAME

        # which prompt text will the real draft pipeline use?
        tpl = await PromptManager().get_template(DRAFT_PROMPT_NAME)
        fb = _FALLBACK_PROMPTS[DRAFT_PROMPT_NAME]
        prompt_info = {"prompt_name": DRAFT_PROMPT_NAME,
                       "system_sha256": hashlib.sha256(tpl["system_prompt"].encode()).hexdigest(),
                       "user_template_sha256": hashlib.sha256(tpl["user_prompt_template"].encode()).hexdigest(),
                       "identical_to_code_fallback": tpl == fb}
        print("prompt:", prompt_info)
        if tpl != fb:
            print("WARNING: DB prompt differs from the code fallback", file=sys.stderr)

        done = {c["unit"] for c in metrics._read_jsonl(out / "checkpoint.jsonl")}
        if not resume:
            seeded = await dseed.seed_styles(ds)
        else:
            seeded = {"user_ids": {p: str(dseed.user_uuid(p)) for p in ds["personas"]},
                      "conn_ids": {p: str(dseed.uuid.uuid5(dseed.NS, f"conn:{p}")) for p in ds["personas"]}}
        stop = None

        async def commit(unit, recs_path, rows, calls, wall):
            append_jsonl(out / "calls.jsonl", calls)
            append_jsonl(out / recs_path, rows)
            append_jsonl(out / "checkpoint.jsonl", [{"unit": unit, "wall_ms": wall, "n_calls": len(calls)}])

        # ---- phase 2: profiles
        prof_pipe = create_profile_pipeline()
        for pid in ds["personas"]:
            unit = f"profile|{pid}"
            if unit in done:
                continue
            try:
                r, calls = await run_profile(pid, seeded["user_ids"][pid], prof_pipe)
            except (BudgetExceeded, asyncio.TimeoutError) as e:
                stop = "budget" if isinstance(e, BudgetExceeded) else "timeout"
                break
            await commit(unit, "profiles.jsonl", [r], calls, r["wall_ms"])
            print(f"profile {pid}: valid={r['valid']} tone={(r['profile'] or {}).get('preferred_tone')} "
                  f"tokens={r['usage']['input_tokens']}+{r['usage']['output_tokens']}")
            if not r["valid"]:
                stop = "invalid_profile"
                break

        # ---- phase 3/4: drafts
        if not stop:
            if not resume:
                th = await dseed.seed_threads(ds, seeded["conn_ids"])
                seeded["thread_ids"] = th["thread_ids"]
                print(f"seeded {len(th['thread_ids'])} eval threads, {th['messages']} messages")
            else:
                seeded["thread_ids"] = {t["id"]: str(dseed.thread_uuid(t["id"])) for t in ds["threads"]}
            draft_pipe = create_draft_pipeline()
            subset = None
            if args.subset != "all":
                subset = set(json.loads((DATA / "split.json").read_text(encoding="utf-8"))[args.subset])
            for arm in args.arms.split(","):
                if arm == "no_profile" and f"arm_switch|no_profile" not in done:
                    async with get_engine().begin() as conn:
                        await conn.execute(text("DELETE FROM user_profiles"))
                    append_jsonl(out / "checkpoint.jsonl", [{"unit": "arm_switch|no_profile", "wall_ms": 0, "n_calls": 0}])
                for t in ds["threads"]:
                    unit = f"draft|{arm}|{t['id']}"
                    if unit in done or (subset is not None and t["id"] not in subset):
                        continue
                    try:
                        r, calls = await run_draft(arm, t, seeded, draft_pipe)
                    except BudgetExceeded:
                        stop = "budget"
                        break
                    except asyncio.TimeoutError:
                        print(f"TIMEOUT on {unit} (>{UNIT_TIMEOUT_S}s); skipped, re-run to retry", file=sys.stderr)
                        append_jsonl(out / "calls.jsonl", take_unit_calls(unit))
                        stop = "timeout"
                        continue
                    await commit(unit, "drafts.jsonl", [r], calls, r["wall_ms"])
                    if rec.mock_events >= 3:
                        stop = "mock"
                        break
                if stop in ("budget", "mock"):
                    break
        if stop == "budget":
            status, code = "partial_budget_reached", EXIT_BUDGET
        elif stop == "mock":
            status, code = "aborted_mock_detected", EXIT_MOCK
        elif stop:
            status, code = f"partial_{stop}", EXIT_ERR
    finally:
        append_jsonl(out / "calls.jsonl", rec.drain())
        await dispose_engine()

    all_calls = metrics._read_jsonl(out / "calls.jsonl")
    drafts = metrics._read_jsonl(out / "drafts.jsonl")
    summary = {"status": status, "exit_code": code, **git_info(), "preflight": pf, "prompt": prompt_info,
               "n_drafts_recorded": len(drafts), "dataset_manifest": man["files"],
               "mock_events": sum(c.get("role") == "mock" for c in all_calls),
               "llm_calls_total_attempts": sum(c.get("role") in ("primary", "fallback") for c in all_calls),
               "max_llm_calls": args.max_llm_calls, "elapsed_s_this_invocation": round(time.perf_counter() - t_start, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return code


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="bench/results/drafts")
    ap.add_argument("--max-llm-calls", type=int, default=300)
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--arms", default="profile,no_profile", help="comma list of: profile, no_profile (v2 runs use profile only)")
    ap.add_argument("--subset", default="all", choices=["all", "dev", "test"], help="threads from data/split.json (dev = 16, test = 32)")
    args = ap.parse_args()
    try:
        return asyncio.run(amain(args))
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERR


if __name__ == "__main__":
    sys.exit(main())
