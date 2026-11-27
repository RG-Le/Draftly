#!/usr/bin/env python3
"""Validate the synthetic triage dataset (stdlib only; uses jsonschema when installed).

Usage (from anywhere):
    python bench/data/validate.py                      # validate bench/data/raw/*.jsonl, enforce counts
    python bench/data/validate.py --fixture bench/data/fixture_10.jsonl
    python bench/data/validate.py path/to/a.jsonl path/to/b.jsonl

--shard-only checks only the per-shard quotas of the given shard file(s) (use while generating).
--fixture (alias --skip-counts) skips: target counts, per-shard quotas, shard id-prefix and
shard date-window checks. All structural checks still run.

Exit code 0 = everything OK; 1 = at least one error (including counts off by more than +-10%).

Pipeline structure rules mirrored here (ai-engine/src/pipelines/triage_pipeline.py):
  _is_noreply(from)  : lowercase substring "no-reply" | "noreply" | "do-not-reply" anywhere in the From string
  CheckUserRepliedStage / batch reply heuristic:
      user_replies     = messages with is_sent_by_user == True
      incoming_to_user = messages with is_sent_by_user == False whose to_addresses contain the user's
                         email (exact, case-insensitive; CC does NOT count; drafts are NOT excluded but
                         our drafts never list the user in `to`)
      triggers iff both lists are non-empty and last(user_replies).received_at >
                   last(incoming_to_user).received_at (strict)
  CheckDraftInProgressStage: any message with is_draft == True (only reached if reply heuristic did not fire)
  Single mode order : replied -> draft -> noreply(latest NON-draft message) -> llm
  Batch mode order  : noreply(latest message, drafts included) -> replied -> draft -> llm
A record's expected_path must be what BOTH modes compute (so the label is mode independent).
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "schema.json"
PERSONAS_PATH = HERE / "personas.json"
RAW_DIR = HERE / "raw"

GOLD_LABELS = ["reply_needed", "info", "promotions", "junk", "already_replied", "draft_in_progress"]
PATHS = ["llm", "heuristic_noreply", "heuristic_replied", "heuristic_draft"]

# ---- targets (must agree with SHARD_SPEC.md) --------------------------------------------------
# (gold_label, expected_path) -> (total, hard)
CELLS = {
    ("reply_needed", "llm"): (96, 30),
    ("info", "llm"): (66, 20),
    ("promotions", "llm"): (58, 18),
    ("junk", "llm"): (40, 12),
    ("already_replied", "llm"): (6, 6),
    ("reply_needed", "heuristic_noreply"): (4, 4),
    ("info", "heuristic_noreply"): (26, 4),
    ("promotions", "heuristic_noreply"): (7, 7),
    ("junk", "heuristic_noreply"): (3, 3),
    ("already_replied", "heuristic_replied"): (30, 6),
    ("draft_in_progress", "heuristic_draft"): (24, 4),
}
# shard -> (gold, path) -> (total, hard)
SHARD_QUOTAS = {
    1: {("reply_needed", "llm"): (24, 8), ("info", "llm"): (17, 5), ("promotions", "llm"): (14, 4),
        ("junk", "llm"): (10, 3), ("already_replied", "llm"): (2, 2),
        ("reply_needed", "heuristic_noreply"): (1, 1), ("info", "heuristic_noreply"): (6, 1),
        ("promotions", "heuristic_noreply"): (2, 2), ("junk", "heuristic_noreply"): (1, 1),
        ("already_replied", "heuristic_replied"): (7, 1), ("draft_in_progress", "heuristic_draft"): (6, 1)},
    2: {("reply_needed", "llm"): (24, 8), ("info", "llm"): (17, 5), ("promotions", "llm"): (14, 4),
        ("junk", "llm"): (10, 3), ("already_replied", "llm"): (2, 2),
        ("reply_needed", "heuristic_noreply"): (1, 1), ("info", "heuristic_noreply"): (6, 1),
        ("promotions", "heuristic_noreply"): (2, 2), ("junk", "heuristic_noreply"): (1, 1),
        ("already_replied", "heuristic_replied"): (7, 1), ("draft_in_progress", "heuristic_draft"): (6, 1)},
    3: {("reply_needed", "llm"): (24, 7), ("info", "llm"): (16, 5), ("promotions", "llm"): (15, 5),
        ("junk", "llm"): (10, 3), ("already_replied", "llm"): (1, 1),
        ("reply_needed", "heuristic_noreply"): (1, 1), ("info", "heuristic_noreply"): (7, 1),
        ("promotions", "heuristic_noreply"): (2, 2), ("junk", "heuristic_noreply"): (0, 0),
        ("already_replied", "heuristic_replied"): (8, 2), ("draft_in_progress", "heuristic_draft"): (6, 1)},
    4: {("reply_needed", "llm"): (24, 7), ("info", "llm"): (16, 5), ("promotions", "llm"): (15, 5),
        ("junk", "llm"): (10, 3), ("already_replied", "llm"): (1, 1),
        ("reply_needed", "heuristic_noreply"): (1, 1), ("info", "heuristic_noreply"): (7, 1),
        ("promotions", "heuristic_noreply"): (1, 1), ("junk", "heuristic_noreply"): (1, 1),
        ("already_replied", "heuristic_replied"): (8, 2), ("draft_in_progress", "heuristic_draft"): (6, 1)},
}
SHARD_WINDOWS = {  # inclusive, evaluated on the calendar date in the message's own UTC offset
    1: ("2026-01-05", "2026-03-31"),
    2: ("2026-04-01", "2026-06-30"),
    3: ("2026-07-01", "2026-09-30"),
    4: ("2026-10-01", "2026-11-20"),
}
TOLERANCE = 0.10      # relative, per-bucket and total
ABS_SLACK = 1         # small buckets may differ by this many records
MIN_HARD_FRACTION = 0.25

NOREPLY_TOKENS = ("no-reply", "noreply", "do-not-reply")
ADDR_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
SUBJ_PREFIX_RE = re.compile(r"^\s*((re|fwd?|aw|sv)\s*:\s*)+", re.I)


# ---- helpers ----------------------------------------------------------------------------------
def parse_ts(s: str) -> datetime:
    if not ISO_RE.match(s):
        raise ValueError(f"not ISO 8601 with offset: {s!r}")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s)


def bare(addr: str) -> str:
    m = ADDR_RE.search(addr or "")
    return m.group(0).lower() if m else (addr or "").lower()


def is_noreply(from_str: str) -> bool:
    low = (from_str or "").lower()
    return any(t in low for t in NOREPLY_TOKENS)


def norm_subject(s: str) -> str:
    return re.sub(r"\s+", " ", SUBJ_PREFIX_RE.sub("", s or "")).strip().lower()


def reply_heuristic(msgs: list[dict], user_email: str) -> bool:
    user_replies, incoming = [], []
    for m in msgs:
        if m["is_sent_by_user"]:
            user_replies.append(m)
        elif any(user_email == (a or "").lower() for a in m["to"]):
            incoming.append(m)
    if not incoming or not user_replies:
        return False
    return parse_ts(user_replies[-1]["received_at"]) > parse_ts(incoming[-1]["received_at"])


def simulate_paths(msgs: list[dict], user_email: str) -> tuple[str, str]:
    """Return (single_mode_path, batch_mode_path)."""
    replied = reply_heuristic(msgs, user_email)
    draft = any(m["is_draft"] for m in msgs)
    non_draft = [m for m in msgs if not m["is_draft"]]
    # single mode: replied -> draft -> noreply(latest non-draft) -> llm
    if replied:
        single = "heuristic_replied"
    elif draft:
        single = "heuristic_draft"
    elif non_draft and is_noreply(non_draft[-1]["from"]):
        single = "heuristic_noreply"
    else:
        single = "llm"
    # batch mode: noreply(latest incl. drafts) -> replied -> draft -> llm
    if msgs and is_noreply(msgs[-1]["from"]):
        batch = "heuristic_noreply"
    elif replied:
        batch = "heuristic_replied"
    elif draft:
        batch = "heuristic_draft"
    else:
        batch = "llm"
    return single, batch


# ---- schema validation ------------------------------------------------------------------------
def load_json(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def manual_schema_check(rec: dict) -> list[str]:
    """Fallback when jsonschema is not installed. Mirrors schema.json."""
    errs: list[str] = []
    req = ["id", "persona_id", "messages", "gold_label", "expected_path", "difficulty", "notes"]
    for k in req:
        if k not in rec:
            errs.append(f"missing field {k}")
    extra = set(rec) - set(req)
    if extra:
        errs.append(f"unexpected fields {sorted(extra)}")
    if errs:
        return errs
    if not (isinstance(rec["id"], str) and re.match(r"^[a-z][a-z0-9]*-[0-9]{2,4}$", rec["id"])):
        errs.append("bad id format")
    if not (isinstance(rec["persona_id"], str) and re.match(r"^pers_[a-z]+$", rec["persona_id"])):
        errs.append("bad persona_id format")
    if rec["gold_label"] not in GOLD_LABELS:
        errs.append(f"bad gold_label {rec['gold_label']!r}")
    if rec["expected_path"] not in PATHS:
        errs.append(f"bad expected_path {rec['expected_path']!r}")
    if rec["difficulty"] not in ("easy", "hard"):
        errs.append(f"bad difficulty {rec['difficulty']!r}")
    if not (isinstance(rec["notes"], str) and 8 <= len(rec["notes"]) <= 400):
        errs.append("notes must be a string of 8..400 chars")
    msgs = rec["messages"]
    if not (isinstance(msgs, list) and 1 <= len(msgs) <= 5):
        return errs + ["messages must be a list of 1..5 items"]
    addr_re = re.compile(r"^" + ADDR_RE.pattern + r"$")
    from_re = re.compile(r"^(\"?[^<>@\"]{1,80}\"? <" + ADDR_RE.pattern + r">|" + ADDR_RE.pattern + r")$")
    mkeys = ["from", "to", "cc", "subject", "body_text", "received_at", "is_sent_by_user", "is_draft"]
    for i, m in enumerate(msgs):
        p = f"messages[{i}]"
        if not isinstance(m, dict):
            errs.append(f"{p} not an object")
            continue
        for k in mkeys:
            if k not in m:
                errs.append(f"{p} missing {k}")
        if set(m) - set(mkeys):
            errs.append(f"{p} unexpected fields {sorted(set(m) - set(mkeys))}")
        if any(k not in m for k in mkeys):
            continue
        if not (isinstance(m["from"], str) and from_re.match(m["from"])):
            errs.append(f"{p}.from malformed")
        for k, lo in (("to", 1), ("cc", 0)):
            v = m[k]
            if not (isinstance(v, list) and lo <= len(v) <= 12 and all(isinstance(a, str) and addr_re.match(a) for a in v)):
                errs.append(f"{p}.{k} must be list of {lo}..12 bare addresses")
        if not (isinstance(m["subject"], str) and 3 <= len(m["subject"]) <= 200):
            errs.append(f"{p}.subject length")
        if not (isinstance(m["body_text"], str) and 1 <= len(m["body_text"]) <= 6000):
            errs.append(f"{p}.body_text length")
        if not (isinstance(m["received_at"], str) and ISO_RE.match(m["received_at"])):
            errs.append(f"{p}.received_at not ISO 8601 with offset")
        for k in ("is_sent_by_user", "is_draft"):
            if not isinstance(m[k], bool):
                errs.append(f"{p}.{k} must be boolean")
    return errs


def make_schema_checker():
    schema = load_json(SCHEMA_PATH)
    try:
        import jsonschema  # type: ignore

        validator_cls = jsonschema.validators.validator_for(schema)
        validator_cls.check_schema(schema)
        validator = validator_cls(schema)

        def check(rec):
            return [f"{'/'.join(str(x) for x in e.absolute_path) or '<root>'}: {e.message[:160]}"
                    for e in sorted(validator.iter_errors(rec), key=lambda e: list(e.absolute_path))]

        return check, "jsonschema"
    except ImportError:
        return manual_schema_check, "manual (jsonschema not installed)"


# ---- per-record semantic checks -----------------------------------------------------------------
def check_record(rec: dict, persona: dict, shard: int | None, fixture: bool) -> list[str]:
    errs: list[str] = []
    user = persona["email"].lower()
    msgs = rec["messages"]
    rid = rec["id"]

    # chronology (strictly increasing instants) + parse
    prev = None
    for i, m in enumerate(msgs):
        try:
            ts = parse_ts(m["received_at"])
        except ValueError as e:
            errs.append(f"{rid}: messages[{i}] {e}")
            continue
        if prev is not None and not ts > prev:
            errs.append(f"{rid}: messages[{i}] not strictly after messages[{i-1}] (chronology)")
        prev = ts
        if shard is not None and not fixture:
            lo, hi = SHARD_WINDOWS[shard]
            day = m["received_at"][:10]  # calendar date in the message's own offset
            if not (lo <= day <= hi):
                errs.append(f"{rid}: messages[{i}] date {day} outside shard {shard} window {lo}..{hi}")

    # subject consistency inside a thread
    subs = {norm_subject(m["subject"]) for m in msgs}
    if len(subs) > 1:
        errs.append(f"{rid}: messages have differing normalized subjects {sorted(subs)}")

    # is_sent_by_user / is_draft consistency with persona email
    drafts = [i for i, m in enumerate(msgs) if m["is_draft"]]
    if len(drafts) > 1:
        errs.append(f"{rid}: more than one draft message")
    if drafts and drafts[0] != len(msgs) - 1:
        errs.append(f"{rid}: draft must be the last message")
    for i, m in enumerate(msgs):
        from_user = bare(m["from"]) == user
        if m["is_draft"]:
            if not from_user:
                errs.append(f"{rid}: messages[{i}] is_draft but from != persona email")
            if m["is_sent_by_user"]:
                errs.append(f"{rid}: messages[{i}] is_draft and is_sent_by_user both true (drafts carry only the DRAFT label)")
        else:
            if m["is_sent_by_user"] != from_user:
                errs.append(f"{rid}: messages[{i}] is_sent_by_user={m['is_sent_by_user']} but from persona? {from_user}")
        if from_user and user in [bare(a) for a in m["to"]]:
            errs.append(f"{rid}: messages[{i}] sent by persona to themself")
        if from_user:
            if any(is_noreply(a) for a in m["to"]) and not m["is_draft"]:
                errs.append(f"{rid}: messages[{i}] user replies to a no-reply address")
        else:
            recips = {bare(a) for a in m["to"] + m["cc"]}
            if user not in recips and not rec["notes"].startswith("ADV:"):
                errs.append(f"{rid}: messages[{i}] incoming message does not include persona in to/cc (allowed only for ADV records)")
    if not any(not m["is_draft"] for m in msgs):
        errs.append(f"{rid}: no non-draft message")
    if msgs and (msgs[0]["is_draft"] or msgs[0]["is_sent_by_user"]):
        errs.append(f"{rid}: first message must be an incoming message (not a draft, not sent by the persona)")

    # expected_path vs structure (both pipeline modes)
    single, batch = simulate_paths(msgs, user)
    if single != batch:
        errs.append(f"{rid}: structure is mode-dependent (single={single}, batch={batch}); regenerate with an unambiguous structure")
    if rec["expected_path"] != single:
        errs.append(f"{rid}: expected_path={rec['expected_path']} but pipeline single-mode path is {single}")
    if rec["expected_path"] != batch:
        errs.append(f"{rid}: expected_path={rec['expected_path']} but pipeline batch-mode path is {batch}")

    # gold/path coherence
    g, p = rec["gold_label"], rec["expected_path"]
    if p == "heuristic_replied":
        if g != "already_replied":
            errs.append(f"{rid}: heuristic_replied requires gold already_replied")
        if drafts:
            errs.append(f"{rid}: heuristic_replied threads must not contain a draft")
    if p == "heuristic_draft" and g != "draft_in_progress":
        errs.append(f"{rid}: heuristic_draft requires gold draft_in_progress")
    if g == "draft_in_progress" and p != "heuristic_draft":
        errs.append(f"{rid}: gold draft_in_progress requires expected_path heuristic_draft")
    if g == "already_replied" and p not in ("heuristic_replied", "llm"):
        errs.append(f"{rid}: gold already_replied only allowed with heuristic_replied or llm path")
    if g == "already_replied" and not any(m["is_sent_by_user"] for m in msgs):
        errs.append(f"{rid}: gold already_replied needs at least one is_sent_by_user message")
    if p == "heuristic_noreply" and g in ("already_replied", "draft_in_progress"):
        errs.append(f"{rid}: heuristic_noreply cannot have gold {g}")
    if p == "heuristic_noreply" and not is_noreply(msgs[-1]["from"]) and not is_noreply([m for m in msgs if not m["is_draft"]][-1]["from"]):
        errs.append(f"{rid}: heuristic_noreply but latest sender is not a no-reply address")

    # ADV tagging convention
    adv_structural = (p == "heuristic_noreply" and g != "info") or (g == "already_replied" and p == "llm")
    if adv_structural and not rec["notes"].startswith("ADV:"):
        errs.append(f"{rid}: notes must start with 'ADV: ' (pipeline heuristic/path disagrees with gold)")
    if adv_structural and rec["difficulty"] != "hard":
        errs.append(f"{rid}: adversarial records must have difficulty=hard")
    return errs


# ---- counting -------------------------------------------------------------------------------------
def within(actual: int, target: int) -> bool:
    return abs(actual - target) <= max(ABS_SLACK, TOLERANCE * target)


def count_report(records: list[dict]) -> list[str]:
    errs: list[str] = []
    by_gold = Counter(r["gold_label"] for r in records)
    by_path = Counter(r["expected_path"] for r in records)
    by_diff = Counter(r["difficulty"] for r in records)
    cell = Counter((r["gold_label"], r["expected_path"]) for r in records)
    cell_hard = Counter((r["gold_label"], r["expected_path"]) for r in records if r["difficulty"] == "hard")

    t_gold, t_path = Counter(), Counter()
    t_hard = 0
    t_total = 0
    for (g, p), (n, h) in CELLS.items():
        t_gold[g] += n
        t_path[p] += n
        t_hard += h
        t_total += n
    t_easy = t_total - t_hard

    def line(name, actual, target):
        ok = within(actual, target)
        lo, hi = target - max(ABS_SLACK, TOLERANCE * target), target + max(ABS_SLACK, TOLERANCE * target)
        print(f"  {name:<34} actual={actual:>4} target={target:>4} allowed=[{lo:.1f}, {hi:.1f}] {'OK' if ok else 'OFF'}")
        if not ok:
            errs.append(f"count off: {name} actual={actual} target={target}")

    print("\n== counts vs target (tolerance +-10%, min slack 1) ==")
    line("TOTAL", len(records), t_total)
    print(" gold_label")
    for g in GOLD_LABELS:
        line(g, by_gold[g], t_gold[g])
    print(" expected_path")
    for p in PATHS:
        line(p, by_path[p], t_path[p])
    print(" difficulty")
    line("hard", by_diff["hard"], t_hard)
    line("easy", by_diff["easy"], t_easy)
    frac = by_diff["hard"] / len(records) if records else 0
    ok = frac >= MIN_HARD_FRACTION
    print(f"  hard fraction = {frac:.3f} (required >= {MIN_HARD_FRACTION}) {'OK' if ok else 'OFF'}")
    if not ok:
        errs.append(f"hard fraction {frac:.3f} < {MIN_HARD_FRACTION}")
    no_reply_total = by_path["heuristic_noreply"]
    print(f" (no-reply threads: {no_reply_total}, already-replied heuristic: {by_path['heuristic_replied']}, drafts: {by_path['heuristic_draft']})")
    print(" gold x path cells (total / hard)")
    for (g, p), (n, h) in CELLS.items():
        line(f"{g}|{p}", cell[(g, p)], n)
        line(f"{g}|{p}|hard", cell_hard[(g, p)], h)
    extra = [k for k in cell if k not in CELLS]
    for k in extra:
        print(f"  UNEXPECTED cell {k}: {cell[k]}")
        errs.append(f"unexpected gold/path combination {k} x{cell[k]}")
    adv = sum(1 for r in records if r["notes"].startswith("ADV:"))
    print(f" adversarial (notes start with 'ADV:'): {adv}")
    return errs


def shard_report(records_by_shard: dict[int, list[dict]]) -> list[str]:
    errs: list[str] = []
    print("\n== per-shard quotas (exact quota; deviations beyond +-10%/slack 1 are errors) ==")
    for s in sorted(records_by_shard):
        if s not in SHARD_QUOTAS:
            continue
        recs = records_by_shard[s]
        cell = Counter((r["gold_label"], r["expected_path"]) for r in recs)
        cell_hard = Counter((r["gold_label"], r["expected_path"]) for r in recs if r["difficulty"] == "hard")
        target_total = sum(n for n, _ in SHARD_QUOTAS[s].values())
        bad = 0
        for k, (n, h) in SHARD_QUOTAS[s].items():
            if cell[k] != n or cell_hard[k] != h:
                bad += 1
                print(f"  shard {s} {k}: total {cell[k]}/{n}, hard {cell_hard[k]}/{h}")
                if not (within(cell[k], n) and within(cell_hard[k], h)):
                    errs.append(f"shard {s} quota {k}: total {cell[k]}/{n}, hard {cell_hard[k]}/{h}")
        print(f"  shard {s}: {len(recs)}/{target_total} records, {bad} cell(s) differ from exact quota")
    return errs


# ---- main -----------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="jsonl files (default: bench/data/raw/*.jsonl)")
    ap.add_argument("--fixture", "--skip-counts", dest="fixture", action="store_true",
                    help="skip count targets, shard quotas, shard id-prefix and date-window checks")
    ap.add_argument("--shard-only", action="store_true",
                    help="while generating: check only per-shard quotas (no global counts); NOT sufficient for final acceptance")
    args = ap.parse_args()

    files = [Path(f) for f in args.files] if args.files else sorted(Path(p) for p in glob.glob(str(RAW_DIR / "*.jsonl")))
    if not files:
        print(f"ERROR: no jsonl files found in {RAW_DIR}")
        return 1

    schema_check, schema_mode = make_schema_checker()
    personas = {p["id"]: p for p in load_json(PERSONAS_PATH)["personas"]}
    print(f"schema validation: {schema_mode}; personas: {len(personas)}; files: {[f.name for f in files]}")

    errors: list[str] = []
    all_records: list[dict] = []
    by_shard: dict[int, list[dict]] = {}
    seen_ids: dict[str, str] = {}
    seen_subjects: dict[str, str] = {}

    for f in files:
        m = re.match(r"shard_(\d+)\.jsonl$", f.name)
        shard = int(m.group(1)) if m else None
        if shard is not None and shard not in SHARD_WINDOWS and not args.fixture:
            errors.append(f"{f.name}: unknown shard number {shard}")
        try:
            text = f.read_text(encoding="utf-8")
        except OSError as e:
            errors.append(f"{f}: cannot read ({e})")
            continue
        for ln, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            where = f"{f.name}:{ln}"
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"{where}: invalid JSON ({e})")
                continue
            serrs = schema_check(rec)
            if serrs:
                errors.extend(f"{where}: schema: {e}" for e in serrs[:6])
                continue
            rid = rec["id"]
            if rid in seen_ids:
                errors.append(f"{where}: duplicate id {rid} (also in {seen_ids[rid]})")
            seen_ids[rid] = where
            if shard is not None and not args.fixture and not rid.startswith(f"s{shard}-"):
                errors.append(f"{where}: id {rid} must start with 's{shard}-'")
            persona = personas.get(rec["persona_id"])
            if persona is None:
                errors.append(f"{where}: unknown persona_id {rec['persona_id']}")
                continue
            subj = norm_subject(rec["messages"][0]["subject"])
            if subj in seen_subjects:
                errors.append(f"{where}: duplicate subject {subj!r} (id {rid}; also {seen_subjects[subj]})")
            seen_subjects[subj] = f"{where} ({rid})"
            errors.extend(f"{where}: {e}" for e in check_record(rec, persona, shard, args.fixture))
            all_records.append(rec)
            if shard is not None:
                by_shard.setdefault(shard, []).append(rec)

    print(f"records parsed and schema-valid: {len(all_records)}")
    if args.fixture:
        print("\n== counts (informational; count check skipped via --fixture) ==")
        for name, key in (("gold_label", "gold_label"), ("expected_path", "expected_path"), ("difficulty", "difficulty")):
            print(f"  {name}: {dict(Counter(r[key] for r in all_records))}")
    elif args.shard_only:
        errors.extend(shard_report(by_shard))
        print("\n(--shard-only: global counts NOT checked; run without it on all four shards before accepting)")
    else:
        errors.extend(count_report(all_records))
        errors.extend(shard_report(by_shard))

    print()
    if errors:
        shown = errors[:60]
        print(f"FAILED with {len(errors)} error(s):")
        for e in shown:
            print("  -", e)
        if len(errors) > len(shown):
            print(f"  ... and {len(errors) - len(shown)} more")
        return 1
    print("OK: dataset passes all checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
