// Merge bench/results/concurrency_parts/*.json into bench/results/concurrency_before.json
import fs from 'node:fs';
import path from 'node:path';
import { ROOT } from './lib.mjs';

const dir = path.join(ROOT, 'bench', 'results', 'concurrency_parts');
const out = {
  meta: {
    label: 'BEFORE (no optimistic locking, WP9 not applied)',
    gateway: 'real gateway, NODE_ENV=production, DB draftly_gw, Gmail mock at 127.0.0.1:4010, BullMQ workers in-process',
    reseededBeforeEachScenario: true, generatedAt: new Date().toISOString(),
  },
};
for (const f of fs.readdirSync(dir).sort()) out[f.replace(/\.json$/, '')] = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'));
fs.writeFileSync(path.join(ROOT, 'bench', 'results', 'concurrency_before.json'), JSON.stringify(out, null, 2));
console.log('wrote bench/results/concurrency_before.json');
