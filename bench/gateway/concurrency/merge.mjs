// Merge bench/results/concurrency_parts/*.json into bench/results/concurrency_<BENCH_LABEL>.json (before|after, default after).
// Never overwrites an existing concurrency_before.json (that file is the frozen pre-fix measurement).
import fs from 'node:fs';
import path from 'node:path';
import { ROOT } from './lib.mjs';

const label = process.env.BENCH_LABEL || 'after';
if (!['before', 'after'].includes(label)) throw new Error('BENCH_LABEL must be before|after');
const outPath = path.join(ROOT, 'bench', 'results', `concurrency_${label}.json`);
if (label === 'before' && fs.existsSync(outPath)) throw new Error('refusing to overwrite ' + outPath);
const dir = path.join(ROOT, 'bench', 'results', label === 'before' ? 'concurrency_parts' : `concurrency_${label}_parts`);
const out = {
  meta: {
    label: label === 'before' ? 'BEFORE (no optimistic locking, WP9 not applied)' : 'AFTER (WP9: optimistic locking on PUT draft, atomic approve, send_failed on retry exhaustion)',
    gateway: 'real gateway, NODE_ENV=production, DB draftly_gw, Gmail mock at 127.0.0.1:4010, BullMQ workers in-process',
    reseededBeforeEachScenario: true, generatedAt: new Date().toISOString(),
  },
};
for (const f of fs.readdirSync(dir).sort()) out[f.replace(/\.json$/, '')] = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
fs.writeFileSync(outPath, JSON.stringify(out, null, 2));
console.log(`wrote ${outPath}`);
