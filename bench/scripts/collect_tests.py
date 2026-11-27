#!/usr/bin/env python
"""Run both unit-test suites with coverage and write bench/results/tests.json (WP8 / M7).

Reproduce (from repo root, Git Bash):
    source bench/scripts/env.sh && "$BENCH_PY" bench/scripts/collect_tests.py

What it does
  1. Best effort: make sure the throw-away Postgres database `draftly_test` exists and is migrated
     (bench Postgres at 127.0.0.1:55432). If that fails, the integration tests simply skip.
  2. ai-engine : pytest (cwd=ai-engine) with pytest-cov  -> junit xml + coverage json
  3. gateway   : node --import tsx --test with --experimental-test-coverage -> TAP + lcov
  4. Parse everything and write bench/results/tests.json (counts, pass/fail/xfail/todo, line coverage).

No LLM call and no network beyond localhost Postgres: the LLM and DB session factories are patched in the tests.
It never reads .env and never touches the `draftly` / `draftly_gw` databases.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AI = ROOT / "ai-engine"
GW = ROOT / "gateway"
OUT = ROOT / "bench" / "results" / "tests.json"
TEST_DB = "draftly_test"

# modules the Python unit tests target (everything else in src/ is Celery/FastAPI wiring, not unit-tested)
AI_TARGET_MODULES = [
    "src/pipelines/base.py",
    "src/pipelines/triage_pipeline.py",
    "src/pipelines/draft_pipeline.py",
    "src/infrastructure/llm/llm_service.py",
    "src/infrastructure/llm/prompt_manager.py",
]


def bench_env() -> dict:
    env = dict(os.environ)
    defaults = {
        "DB_HOST": "127.0.0.1", "DB_PORT": "55432", "DB_USER": "draftly", "DB_PASSWORD": "bench_pw",
        "DB_NAME": TEST_DB, "DB_SSL": "false", "REDIS_URL": "redis://127.0.0.1:56379",
        "BENCH_ROOT": str(ROOT),
    }
    for k, v in defaults.items():
        env.setdefault(k, v)
    env["DB_NAME"] = TEST_DB  # never anything else
    env["PYTHONPATH"] = os.pathsep.join([str(AI), str(ROOT)])
    env.pop("AI_WORKER_URL", None)
    return env


def log(msg: str) -> None:
    print(f"[collect_tests] {msg}", flush=True)


# --------------------------------------------------------------------------- DB prep (best effort)
def ensure_test_db(env: dict) -> str:
    try:
        import asyncio
        import asyncpg
    except ImportError:
        return "asyncpg missing; integration tests will skip"

    conn_kw = dict(host=env["DB_HOST"], port=int(env["DB_PORT"]), user=env["DB_USER"], password=env["DB_PASSWORD"])

    async def prep() -> bool:
        admin = await asyncpg.connect(database="postgres", timeout=5, **conn_kw)
        try:
            if not await admin.fetchval("select 1 from pg_database where datname=$1", TEST_DB):
                await admin.execute(f'create database "{TEST_DB}"')
        finally:
            await admin.close()
        c = await asyncpg.connect(database=TEST_DB, timeout=5, **conn_kw)
        try:
            return bool(await c.fetchval(
                "select count(*) from information_schema.columns where table_name='email_messages' and column_name='is_draft'"))
        finally:
            await c.close()

    try:
        migrated = asyncio.run(prep())
    except Exception as e:
        return f"{TEST_DB} not reachable ({type(e).__name__}); integration tests will skip"
    if migrated:
        return "ready"
    node = shutil.which("node")
    if not node:
        return "node missing; cannot migrate"
    r = subprocess.run([node, "--import", "tsx", str(ROOT / "bench" / "gateway" / "migrate.mjs")],
                       cwd=GW, env=env, capture_output=True, text=True)
    return "migrated" if r.returncode == 0 else f"migration failed: {r.stderr.strip()[-200:]}"


# --------------------------------------------------------------------------- python suite
def run_python(env: dict, tmp: Path) -> dict:
    junit, covjson = tmp / "pytest.xml", tmp / "cov.json"
    cenv = dict(env, COVERAGE_FILE=str(tmp / ".coverage"))
    cmd = [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider",
           f"--junitxml={junit}", "--cov=src", f"--cov-report=json:{covjson}", "--cov-report=term"]
    log("ai-engine: " + " ".join(cmd[2:]))
    t0 = time.time()
    r = subprocess.run(cmd, cwd=AI, env=cenv, capture_output=True, text=True, encoding="utf-8", errors="replace")
    dur = round(time.time() - t0, 2)
    (tmp / "pytest.log").write_text(r.stdout + r.stderr, encoding="utf-8")

    counts = {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "xfailed": 0, "skipped": 0}
    integ = {"tests": 0, "passed": 0, "skipped": 0, "failed": 0}
    xfails, failures = [], []
    if junit.exists():
        for tc in ET.parse(junit).getroot().iter("testcase"):
            name = f'{tc.get("classname")}::{tc.get("name")}'
            is_integ = ".integration." in f'.{tc.get("classname")}.'
            counts["tests"] += 1
            integ["tests"] += is_integ
            sk, fl, er = tc.find("skipped"), tc.find("failure"), tc.find("error")
            if sk is not None and (sk.get("type") or "") == "pytest.xfail":
                counts["xfailed"] += 1
                xfails.append({"test": name, "reason": (sk.get("message") or "").removeprefix("reason: ")})
            elif sk is not None:
                counts["skipped"] += 1
                integ["skipped"] += is_integ
            elif fl is not None:
                counts["failed"] += 1
                integ["failed"] += is_integ
                failures.append(name)
            elif er is not None:
                counts["errors"] += 1
                failures.append(name)
            else:
                counts["passed"] += 1
                integ["passed"] += is_integ
    else:
        log("WARNING: no junit xml produced; see pytest log")
        sys.stderr.write((r.stdout + r.stderr)[-3000:])

    modules, total = {}, None
    if covjson.exists():
        cov = json.loads(covjson.read_text(encoding="utf-8"))
        for path, d in cov["files"].items():
            s = d["summary"]
            modules[Path(path).as_posix()] = {
                "statements": s["num_statements"], "covered": s["covered_lines"],
                "line_pct": round(s["percent_covered"], 2),
            }
        t = cov["totals"]
        total = {"statements": t["num_statements"], "covered": t["covered_lines"],
                 "line_pct": round(t["percent_covered"], 2)}
    tgt = [modules[m] for m in AI_TARGET_MODULES if m in modules]
    ts, tc_ = sum(m["statements"] for m in tgt), sum(m["covered"] for m in tgt)
    return {
        "exit_code": r.returncode, "duration_s": dur, **counts, "integration": integ,
        "xfail_details": xfails, "failures": failures,
        "coverage": {
            "tool": "pytest-cov (coverage.py, statement/line coverage)",
            "scope": "all files under ai-engine/src (unexecuted files count as 0%)",
            "total": total,
            "target_modules": {"statements": ts, "covered": tc_, "line_pct": round(100 * tc_ / ts, 2) if ts else None,
                               "files": AI_TARGET_MODULES},
            "modules": dict(sorted(modules.items())),
        },
    }


# --------------------------------------------------------------------------- node suite
def parse_lcov(text: str) -> dict:
    mods, cur = {}, None
    for line in text.splitlines():
        if line.startswith("SF:"):
            cur = line[3:].replace("\\", "/")
            mods[cur] = {"statements": 0, "covered": 0}
        elif line.startswith("LF:") and cur:
            mods[cur]["statements"] = int(line[3:])
        elif line.startswith("LH:") and cur:
            mods[cur]["covered"] = int(line[3:])
    for m in mods.values():
        m["line_pct"] = round(100 * m["covered"] / m["statements"], 2) if m["statements"] else 100.0
    return mods


def count_code_lines(path: Path) -> int:
    n, in_block = 0, False
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip()
        if in_block:
            in_block = "*/" not in s
            continue
        if not s or s.startswith("//") or s in "{}();,":
            continue
        if s.startswith("/*"):
            in_block = "*/" not in s
            continue
        n += 1
    return n


def run_node(env: dict, tmp: Path) -> dict:
    node = shutil.which("node")
    if not node:
        return {"error": "node not found"}
    tap, lcov = tmp / "node.tap", tmp / "node.lcov"
    cmd = [node, "--import", "tsx", "--test", "--experimental-test-coverage", "--test-coverage-include=src/**",
           "--test-reporter=tap", f"--test-reporter-destination={tap}",
           "--test-reporter=lcov", f"--test-reporter-destination={lcov}",
           "tests/**/*.test.ts"]
    log("gateway: " + " ".join(cmd[1:]))
    t0 = time.time()
    r = subprocess.run(cmd, cwd=GW, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    dur = round(time.time() - t0, 2)
    tap_txt = tap.read_text(encoding="utf-8", errors="replace") if tap.exists() else ""
    if not tap_txt:
        sys.stderr.write((r.stdout + r.stderr)[-3000:])

    def num(label: str) -> int:
        m = re.search(rf"^# {label} (\d+)", tap_txt, re.M)
        return int(m.group(1)) if m else 0

    # node counts suites in "tests"? No: "tests" = leaf tests, "suites" = describe blocks.
    todos = [{"test": m.group(1).strip(), "reason": m.group(2).strip()}
             for m in re.finditer(r"^\s*not ok \d+ - (.+?) # TODO (.*)$", tap_txt, re.M)]
    tests, passed, failed, todo, skipped = num("tests"), num("pass"), num("fail"), num("todo"), num("skipped")
    mods = parse_lcov(lcov.read_text(encoding="utf-8")) if lcov.exists() else {}
    ts, tc_ = sum(m["statements"] for m in mods.values()), sum(m["covered"] for m in mods.values())

    # approximate whole-src figure: files never loaded by any test count as fully uncovered
    loaded = {Path(p).as_posix() for p in mods}
    unloaded = {}
    for f in sorted((GW / "src").rglob("*.ts")):
        rel = f.relative_to(GW).as_posix()
        if rel not in loaded and "/migrations/" not in rel:
            unloaded[rel] = count_code_lines(f)
    all_stmts = ts + sum(unloaded.values())
    return {
        "exit_code": r.returncode, "duration_s": dur, "tests": tests, "passed": passed, "failed": failed,
        "todo": todo, "skipped": skipped, "todo_details": todos,
        "coverage": {
            "tool": "node --experimental-test-coverage (V8) -> lcov",
            "scope_loaded_files": "src files imported by at least one test",
            "loaded_files_total": {"statements": ts, "covered": tc_, "line_pct": round(100 * tc_ / ts, 2) if ts else None},
            "approx_all_src": {
                "note": "loaded-file lines + non-blank/non-comment lines of never-loaded src files (excl. migrations) as 0%; approximate",
                "statements": all_stmts, "covered": tc_,
                "line_pct": round(100 * tc_ / all_stmts, 2) if all_stmts else None,
                "unloaded_files": unloaded,
            },
            "line_numbers_note": "lcov lines refer to tsx-transpiled output (types/blank lines stripped), so percentages are valid but line numbers do not match source",
            "modules": dict(sorted(mods.items())),
        },
    }


def git_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None
    except Exception:
        return None


def main() -> int:
    env = bench_env()
    db_state = ensure_test_db(env)
    log(f"draftly_test: {db_state}")
    with tempfile.TemporaryDirectory(prefix="draftly-tests-") as d:
        tmp = Path(d)
        py = run_python(env, tmp)
        gw = run_node(env, tmp)

    py_total = py["tests"]
    gw_total = gw.get("tests", 0)
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_sha(),
        "environment": {"python": platform.python_version(), "node": subprocess.run(
            [shutil.which("node") or "node", "--version"], capture_output=True, text=True).stdout.strip(),
            "os": platform.platform(), "draftly_test_db": db_state},
        "reproduce": 'source bench/scripts/env.sh && "$BENCH_PY" bench/scripts/collect_tests.py',
        "offline_guarantee": "LLM (litellm.acompletion) and DB session factories are patched in unit tests; integration tests use only "
                             "localhost Postgres database draftly_test with the LLM patched.",
        "totals": {
            "tests": py_total + gw_total,
            "passed": py["passed"] + gw.get("passed", 0),
            "failed": py["failed"] + py["errors"] + gw.get("failed", 0),
            "xfail_or_todo": py["xfailed"] + gw.get("todo", 0),
            "skipped": py["skipped"] + gw.get("skipped", 0),
        },
        "ai_engine": py,
        "gateway": gw,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    log(f"wrote {OUT.relative_to(ROOT)}")
    t = result["totals"]
    log(f"totals: {t}")
    log(f"ai-engine coverage: total {py['coverage']['total']['line_pct'] if py['coverage']['total'] else 'n/a'}% "
        f"| target modules {py['coverage']['target_modules']['line_pct']}%")
    if gw.get("coverage"):
        log(f"gateway coverage: loaded files {gw['coverage']['loaded_files_total']['line_pct']}% "
            f"| approx all src {gw['coverage']['approx_all_src']['line_pct']}%")
    return 1 if t["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
