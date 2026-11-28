#!/usr/bin/env python3
"""Seeded dev/test split of the frozen 48 draft-eval threads (written BEFORE any draft_v2 generation).

16 dev threads (4 per persona: 1 with an earlier user reply, 3 without) are used to iterate on the prompt (max 3 iterations);
the other 32 are held out and not inspected while iterating.  Refuses to overwrite an existing split.json.
"""
import hashlib, json, random, sys
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
SEED = 20261128
OUT = DATA / "split.json"
if OUT.exists():
    sys.exit("split.json already exists; refusing to overwrite")
th = [json.loads(l) for l in (DATA / "threads.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
rng = random.Random(SEED)
dev = []
for pid in sorted({t["persona_id"] for t in th}):
    prior = sorted(t["id"] for t in th if t["persona_id"] == pid and t["has_prior_user_message"])
    fresh = sorted(t["id"] for t in th if t["persona_id"] == pid and not t["has_prior_user_message"])
    dev += rng.sample(prior, 1) + rng.sample(fresh, 3)
ids = sorted(t["id"] for t in th)
test = [i for i in ids if i not in dev]
assert len(dev) == 16 and len(test) == 32
OUT.write_text(json.dumps({
    "seed": SEED, "method": "per persona: 1 thread with an earlier user reply + 3 without -> dev (4 per persona); rest -> held-out test",
    "threads_sha256": hashlib.sha256((DATA / "threads.jsonl").read_bytes()).hexdigest(),
    "dev": sorted(dev), "test": test}, indent=1), encoding="utf-8")
print("dev:", sorted(dev))
