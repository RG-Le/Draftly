#!/usr/bin/env python3
"""Check that every number in bench/RESULTS.md traces back to a value in a bench/results JSON file.

Usage (repo root, any python >= 3.9, stdlib only):
    python bench/scripts/check_results_refs.py                 # checks RESULTS.md + RESUME_BULLETS.md (lint RESULTS.md)
    python bench/scripts/check_results_refs.py --strict        # lint warnings (numbers with no ref) also fail
    python bench/scripts/check_results_refs.py bench/RESULTS.md --list

Reference syntax (placed directly AFTER the number it supports):

    84.2% [ref: triage_quality.json#arms.single.quality.overall.accuracy *100]

    [ref: <file>#<json.key.path> [modifiers]]

  <file>       file under bench/results/ (or bench/ e.g. data/MANIFEST.json). Short aliases (tq, tc, gl, cb, ts, env, la, mf)
               are accepted, see ALIASES below.
  json.key.path  dotted path; list items are addressed by index (...runs.1.stages). Keys that themselves contain dots
               (model ids such as openai/google/gemini-2.5-flash) are resolved greedily.
  modifiers    *100   the doc shows a percentage but the JSON stores a fraction
               abs     the doc shows the magnitude of a negative value
               ~text   the JSON value is a string (e.g. a text snapshot); assert `text` occurs in it, and that the number
                       written in the doc occurs inside `text`

What is asserted
  * numeric value : the number token immediately before the ref (units like %, ms, s may follow it) equals the JSON value
                    after the same modifiers, rounded HALF-UP to the number of decimals written in the doc.
  * list of N numbers (e.g. a CI): the N number tokens before the ref are matched pairwise, in order.
  * string value  : the last `code span` before the ref equals the value (or is a prefix of it, for dates and hashes).
Fix the DOC if a check fails, never the data.

Lint (warnings, or failures with --strict): numeric-looking tokens in prose/table cells with no ref. Put non-metric numbers
(dates, file:line, commit ids) in `inline code`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1]
RESULTS = BENCH / "results"

ALIASES = {
    "tq": "triage_quality.json",
    "tc": "triage_cost.json",
    "gl": "gateway_load.json",
    "cb": "concurrency_before.json",
    "ts": "tests.json",
    "env": "environment.json",
    "la": "label_agreement.json",
    "mf": "data/MANIFEST.json",
}

REF_RE = re.compile(r"\[ref:\s*([^\]\s#]+)#([^\]\s]+)([^\]]*)\]")
NUM_RE = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
TAIL_OK = re.compile(r"^[\s%A-Za-z×/\)\]\*]{0,10}$")
CODE_SPAN_RE = re.compile(r"`([^`]+)`")
LINT_NUM_RE = re.compile(r"(?<![\w.\-@])(?:\d+\.\d+|\d[\d,]{2,}|\d+%)")

LINT_EXEMPT = {"100", "95%", "200", "401", "404", "409", "429", "500"}
_cache: dict[Path, object] = {}


def load_json(name: str):
    name = ALIASES.get(name, name)
    for base in (RESULTS, BENCH):
        p = base / name
        if p.exists():
            if p not in _cache:
                _cache[p] = json.loads(p.read_text(encoding="utf-8"))
            return _cache[p]
    raise FileNotFoundError(f"no such results file: {name}")


def resolve(obj, parts: list[str]):
    """Walk dotted path; dict keys may contain dots (greedy longest match); list items by integer index."""
    if not parts:
        return obj
    if isinstance(obj, dict):
        for i in range(len(parts), 0, -1):
            key = ".".join(parts[:i])
            if key in obj:
                try:
                    return resolve(obj[key], parts[i:])
                except KeyError:
                    continue
        raise KeyError(".".join(parts))
    if isinstance(obj, list):
        try:
            return resolve(obj[int(parts[0])], parts[1:])
        except (ValueError, IndexError):
            raise KeyError(parts[0])
    raise KeyError(".".join(parts))


def decimals_of(token: str) -> int:
    t = token.replace(",", "")
    return len(t.split(".")[1]) if "." in t else 0


def round_half_up(x: Decimal, d: int) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)


def check_number(token: str, value, mods: set[str]):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return f"JSON value is not a number: {value!r}"
    v = Decimal(str(value))
    if "abs" in mods:
        v = abs(v)
    if "*100" in mods:
        v = v * 100
    d = decimals_of(token)
    doc = Decimal(token.replace(",", ""))
    if round_half_up(v, d) != doc:
        return f"doc says {token}, JSON gives {value!r}{' (x100)' if '*100' in mods else ''} -> {round_half_up(v, d)} at {d} dp"
    return None


def verify_ref(prefix: str, m: re.Match) -> tuple[str | None, list[tuple[int, int]]]:
    """Return (error or None, [(start,end) offsets inside prefix of number tokens that this ref covers])."""
    fname, path, rest = m.group(1), m.group(2), m.group(3).strip()
    needle = None
    if "~" in rest:
        rest, needle = rest.split("~", 1)
        needle = needle.strip()
    mods = set(rest.split())
    try:
        data = load_json(fname)
    except Exception as e:  # noqa: BLE001
        return f"{e}", []
    try:
        value = resolve(data, path.split("."))
    except KeyError as e:
        return f"path not found in {fname}: {path} (stopped at {e})", []

    # restrict to the current table cell
    if "|" in prefix:
        prefix = prefix[prefix.rindex("|") + 1:]
    base = m.start()  # not used for spans, spans are computed relative to prefix start below
    toks = list(NUM_RE.finditer(prefix))

    if isinstance(value, str):
        if needle is not None:
            if needle not in value:
                return f"needle {needle!r} not found in JSON string value of {fname}#{path}", []
            if not toks:
                return "no number before ref", []
            tok = toks[-1]
            if tok.group(0).replace(",", "") not in needle:
                return f"doc number {tok.group(0)} not inside needle {needle!r}", []
            if not TAIL_OK.match(prefix[tok.end():]):
                return "ref is not adjacent to the number it supports", []
            return None, [(tok.start(), tok.end())]
        spans = list(CODE_SPAN_RE.finditer(prefix))
        if not spans:
            return "string ref needs a `code span` right before it", []
        sp = spans[-1]
        txt = sp.group(1)
        if prefix[sp.end():].strip():
            return "ref is not adjacent to the `code span` it supports", []
        if len(txt) < 4 or not (value == txt or value.startswith(txt)):
            return f"doc says `{txt}`, JSON says {value[:60]!r}", []
        return None, []

    if isinstance(value, list):
        n = len(value)
        if n == 0 or len(toks) < n:
            return f"JSON list has {n} items but only {len(toks)} numbers precede the ref", []
        use = toks[-n:]
        if not TAIL_OK.match(prefix[use[-1].end():]):
            return "ref is not adjacent to the numbers it supports", []
        spans = []
        for tok, v in zip(use, value):
            err = check_number(tok.group(0), v, mods)
            if err:
                return err, []
            spans.append((tok.start(), tok.end()))
        return None, spans

    if not toks:
        return "no number before ref", []
    tok = toks[-1]
    if not TAIL_OK.match(prefix[tok.end():]):
        return f"ref is not adjacent to the number it supports (text between: {prefix[tok.end():]!r})", []
    err = check_number(tok.group(0), value, mods)
    return err, [(tok.start(), tok.end())]


def process_file(path: Path, lint: bool):
    errors, warnings, ok = [], [], 0
    in_fence = False
    for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        code_ranges = [(c.start(), c.end()) for c in CODE_SPAN_RE.finditer(line)]
        refs = [r for r in REF_RE.finditer(line) if not any(a <= r.start() < b for a, b in code_ranges)]
        covered: list[tuple[int, int]] = []
        prev_end = 0
        for m in refs:
            prefix = line[prev_end:m.start()]
            err, spans = verify_ref(prefix, m)
            if err:
                errors.append(f"{path.name}:{ln}: [ref: {m.group(1)}#{m.group(2)}] {err}")
            else:
                ok += 1
                off = prev_end
                if "|" in prefix:
                    off = prev_end + prefix.rindex("|") + 1
                covered += [(off + a, off + b) for a, b in spans]
            prev_end = m.end()
        if lint and not line.lstrip().startswith(("#", "<!--", "|-", "|:-")):
            masked = line
            for rx in (REF_RE, CODE_SPAN_RE, re.compile(r"https?://\S+"), re.compile(r"\]\([^)]*\)")):
                masked = rx.sub(lambda mm: " " * len(mm.group(0)), masked)
            for t in LINT_NUM_RE.finditer(masked):
                if t.group(0) in LINT_EXEMPT or masked[max(0, t.start() - 8):t.start()].lower().endswith("section "):
                    continue  # unit words ("per 100"), the CI label, HTTP status codes, "section 1.5" cross-references
                if not any(a <= t.start() and t.end() <= b + 1 for a, b in covered):
                    warnings.append(f"{path.name}:{ln}: number without ref: {t.group(0)!r}  ...{line.strip()[:70]}")
    return errors, warnings, ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*", help="markdown files (default: bench/RESULTS.md, bench/RESUME_BULLETS.md)")
    ap.add_argument("--strict", action="store_true", help="unreferenced numbers in RESULTS.md also fail")
    ap.add_argument("--no-lint", action="store_true")
    ap.add_argument("--list", action="store_true", help="print every warning")
    args = ap.parse_args()
    files = [Path(f) for f in args.files] or [BENCH / "RESULTS.md", BENCH / "RESUME_BULLETS.md"]
    total_err = total_warn = total_ok = 0
    for f in files:
        if not f.exists():
            print(f"MISSING {f}")
            total_err += 1
            continue
        lint = (not args.no_lint) and f.name == "RESULTS.md"
        errs, warns, ok = process_file(f, lint)
        total_ok += ok
        total_err += len(errs)
        total_warn += len(warns)
        print(f"{f.name}: {ok} refs verified, {len(errs)} FAILED, {len(warns)} unreferenced-number warnings")
        for e in errs:
            print("  FAIL", e)
        if args.list or args.strict:
            for w in warns:
                print("  WARN", w)
    if total_err or (args.strict and total_warn):
        print("RESULT: FAIL")
        return 1
    print(f"RESULT: PASS ({total_ok} refs verified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
