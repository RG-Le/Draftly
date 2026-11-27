#!/usr/bin/env python3
"""Smoke tests for the triage harness. Run from anywhere after `source bench/scripts/env.sh`:

    "$BENCH_PY" bench/triage/smoke_test.py            # mock-detection test + metrics self-check (<= ~4 failing calls, no spend)
    "$BENCH_PY" bench/triage/smoke_test.py --live     # additionally runs all 3 arms on bench/data/fixture_10.jsonl (~30 LLM calls)

Mock test: both LLM models are set to invalid ids, so every call fails and the app would silently answer with its
canned mock. The runner must exit non-zero and print "MOCK-DETECTED".
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "bench" / "triage" / "run_triage_eval.py"
FIXTURE = "bench/data/fixture_10.jsonl"


def run_runner(extra: list[str], env_over: dict | None = None, timeout=900):
    env = dict(os.environ)
    env.update(env_over or {})
    return subprocess.run([sys.executable, str(RUNNER), *extra], cwd=ROOT / "ai-engine", env=env,
                          capture_output=True, text=True, timeout=timeout)


def test_mock_detected():
    with tempfile.TemporaryDirectory() as td:
        p = run_runner(["--arm", "single", "--dataset", FIXTURE, "--repeat", "1", "--limit", "10",
                        "--max-llm-calls", "10", "--out", str(Path(td) / "mock_run"), "--fresh"],
                       {"LLM_PRIMARY_MODEL": "openai/invalid-model-for-smoke-test",
                        "LLM_FALLBACK_MODEL": "openai/another-invalid-model-for-smoke-test"})
    out = p.stdout + p.stderr
    assert p.returncode != 0, f"runner exited 0 with invalid models!\n{out[-1500:]}"
    assert "MOCK-DETECTED" in out, f"no mock-detected message in output:\n{out[-1500:]}"
    print(f"PASS mock smoke: exit={p.returncode}, message present")


def test_metrics_consistency():
    """metrics._fast_scores (used for bootstrap) must equal sklearn point estimates."""
    sys.path[:0] = [str(ROOT)]
    import numpy as np
    from sklearn.metrics import accuracy_score, f1_score
    from bench.triage import metrics as M
    rng = np.random.default_rng(1)
    labs = M.LABELS
    g = rng.choice(labs, 200)
    p = np.where(rng.random(200) < 0.7, g, rng.choice(labs, 200))
    recs = [{"id": f"x{i}", "repeat": 0, "gold_label": a, "pred": b, "expected_path": "llm",
             "difficulty": "easy", "unit": "u"} for i, (a, b) in enumerate(zip(g, p))]
    res = M._slice_metrics(recs, n_boot=50)
    assert abs(res["accuracy"] - round(accuracy_score(g, p), 4)) < 1e-9
    f = f1_score(g, p, labels=[l for l in labs if l in set(g)], average="macro", zero_division=0)
    assert abs(res["macro_f1"] - round(f, 4)) < 1e-9, (res["macro_f1"], f)
    assert M.price_for("openai/google/gemini-2.5-flash", M.load_pricing())["input"] == 0.30
    print("PASS metrics self-check (matches sklearn)")


def test_live():
    import json
    with tempfile.TemporaryDirectory() as td:
        for arm in ("naive_single", "single", "batch"):
            out = Path(td) / arm
            p = run_runner(["--arm", arm, "--dataset", FIXTURE, "--repeat", "1", "--limit", "10",
                            "--max-llm-calls", "60", "--out", str(out), "--fresh"])
            assert p.returncode == 0, f"{arm} failed ({p.returncode}):\n{(p.stdout + p.stderr)[-1500:]}"
            s = json.loads((out / "summary.json").read_text())
            for k in ("git_sha", "dataset_sha256", "llm_calls"):
                assert s.get(k), f"{arm}: summary missing {k}"
            assert "primary" in s["llm_calls"] and "fallback" in s["llm_calls"]
            assert s["thread_runs_completed"] == 10 and s["metrics"]["validity"]["invalid"] == 0
            print(f"PASS live {arm}: acc={s['metrics']['quality']['overall']['accuracy']} calls={s['llm_calls']['counted_in_metrics']}")


if __name__ == "__main__":
    test_metrics_consistency()
    test_mock_detected()
    if "--live" in sys.argv:
        test_live()
    print("ALL SMOKE TESTS PASSED")
