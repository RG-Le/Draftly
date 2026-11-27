"""Compare blind audit labels with gold labels -> bench/results/label_agreement.json + adjudication.csv"""
import json, glob, csv, pathlib
from collections import Counter
from sklearn.metrics import cohen_kappa_score
ROOT = pathlib.Path(__file__).resolve().parents[3]
gold = {}
for f in sorted(glob.glob(str(ROOT/'bench/data/raw/shard_*.jsonl'))):
    for l in open(f, encoding='utf-8'):
        if l.strip():
            r = json.loads(l); gold[r['id']] = r
blind = {json.loads(l)['id']: json.loads(l) for l in open(ROOT/'bench/data/audit/blind_labels.jsonl', encoding='utf-8') if l.strip()}
ids = sorted(gold)
assert set(ids) == set(blind), "id mismatch"
g = [gold[i]['gold_label'] for i in ids]; b = [blind[i]['label'] for i in ids]
agree = sum(x == y for x, y in zip(g, b))
per = {}
for c in sorted(set(g)):
    idx = [k for k, x in enumerate(g) if x == c]
    per[c] = {"n": len(idx), "agree": sum(b[k] == c for k in idx)}
dis = [i for i in ids if gold[i]['gold_label'] != blind[i]['label']]
out = {"n": len(ids), "raw_agreement": round(agree/len(ids), 4), "cohen_kappa": round(cohen_kappa_score(g, b), 4),
       "per_class": per, "confusion_pairs": Counter(f"{gold[i]['gold_label']}->{blind[i]['label']}" for i in dis).most_common(),
       "disagreement_ids": dis, "auditor": "blind Claude Sonnet relabel (guide Part A only)", "gold_generator": "Claude Haiku shards"}
(ROOT/'bench/results').mkdir(exist_ok=True)
json.dump(out, open(ROOT/'bench/results/label_agreement.json', 'w'), indent=2)
with open(ROOT/'bench/data/audit/adjudication.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(["id", "gold", "blind", "blind_rule", "gold_notes", "final", "reason"])
    for i in dis: w.writerow([i, gold[i]['gold_label'], blind[i]['label'], blind[i].get('rule', ''), gold[i].get('notes', ''), "", ""])
print(json.dumps({k: out[k] for k in ["n", "raw_agreement", "cohen_kappa", "confusion_pairs"]}, indent=1)); print(len(dis), "disagreements")
