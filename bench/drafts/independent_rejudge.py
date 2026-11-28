"""Score v1 vs v2 drafts with the INDEPENDENT blind judge (Claude Fable, isolated dir, no generation context).
Writes bench/results/draft_eval_v2_independent.json. Paired bootstrap over threads (held-out test split = headline)."""
import json, glob, random, pathlib
from sklearn.metrics import cohen_kappa_score
B = pathlib.Path(__file__).resolve().parents[1]
key = json.load(open(B/'results/drafts_v2/private/mixed_key.json', encoding='utf-8'))
split = json.load(open(B/'drafts/data/split.json', encoding='utf-8'))
ind = {json.loads(l)['item_id']: json.loads(l) for l in open(B/'results/drafts_v2/independent_judge/verdicts_fable.jsonl', encoding='utf-8') if l.strip()}
self_ = {}
for f in glob.glob(str(B/'results/drafts_v2/judge_outputs/*.json')):
    for o in json.load(open(f, encoding='utf-8')): self_[o['item_id']] = o
assert set(ind) == set(key), "item mismatch"

def per_item(o):
    fv = [x['verdict'] for x in o['facts']]; uv = [x['verdict'] for x in o['unknowns']]
    return dict(fp=fv.count('present'), fc=fv.count('contradicted'), fn=len(fv), ua=uv.count('asserted'), un=len(uv),
                inv=1 if o['invented_specifics'] else 0, anyu=1 if 'asserted' in uv else 0)

def table(J, threads):
    rows = {}
    for iid, k in key.items():
        if k['thread_id'] in threads: rows.setdefault(k['thread_id'], {})[k['version']] = per_item(J[iid])
    return rows

def metrics(rows, v):
    S = lambda f: sum(r[v][f] for r in rows.values())
    n = len(rows)
    return {"fact_recall": S('fp')/S('fn'), "contradiction_rate": S('fc')/S('fn'), "invented_specific_draft_rate": S('inv')/n,
            "unknown_asserted_draft_rate": S('anyu')/n, "unknown_asserted_micro": S('ua')/max(1, S('un')), "n_threads": n}

def boot(rows, m, it=2000, seed=7):
    t = list(rows); rng = random.Random(seed); d = []
    for _ in range(it):
        s = {i: rows[x] for i, x in enumerate(rng.choice(t) for _ in t)}
        d.append(metrics(s, 'v2')[m] - metrics(s, 'v1')[m])
    d.sort(); return [d[int(.025*it)], d[int(.975*it)]]

out = {"judge": "Claude Fable, blind, isolated directory, v1/v2 mixed & unlabelled, did not write the prompt",
       "protocol": "bench/drafts/judge_protocol.md", "n_items": len(ind)}
for name, th in [("held_out_test", set(split['test'])), ("all_48", set(split['test']) | set(split['dev']))]:
    rows = table(ind, th); a, b = metrics(rows, 'v1'), metrics(rows, 'v2')
    out[name] = {"v1": a, "v2": b, "diff": {m: b[m]-a[m] for m in a if m != 'n_threads'},
                 "diff_ci95": {m: boot(rows, m) for m in a if m != 'n_threads'}}
# agreement independent vs self judge
fa, fb, ua, ub, ia, ib = [], [], [], [], [], []
for iid in ind:
    A, Bj = ind[iid], self_[iid]
    da = {x['id']: x['verdict'] for x in A['facts']}; db = {x['id']: x['verdict'] for x in Bj['facts']}
    for k in da: fa.append(da[k]); fb.append(db[k])
    da = {x['id']: x['verdict'] for x in A['unknowns']}; db = {x['id']: x['verdict'] for x in Bj['unknowns']}
    for k in da: ua.append(da[k]); ub.append(db[k])
    ia.append(bool(A['invented_specifics'])); ib.append(bool(Bj['invented_specifics']))
ag = lambda x, y: {"agreement": sum(p == q for p, q in zip(x, y))/len(x), "kappa": cohen_kappa_score(x, y), "n": len(x)}
out["agreement_independent_vs_self"] = {"facts": ag(fa, fb), "unknowns": ag(ua, ub), "invented_any": ag(ia, ib)}
json.dump(out, open(B/'results/draft_eval_v2_independent.json', 'w'), indent=2)
r = lambda x: round(100*x, 1)
for name in ["held_out_test", "all_48"]:
    o = out[name]; print(name, "n=", o['v1']['n_threads'])
    for m in o['diff']: print(f"  {m}: {r(o['v1'][m])} -> {r(o['v2'][m])}  diff {r(o['diff'][m])} CI {[r(x) for x in o['diff_ci95'][m]]}")
print({k: (round(v['agreement'], 3), round(v['kappa'], 3)) for k, v in out['agreement_independent_vs_self'].items()})
