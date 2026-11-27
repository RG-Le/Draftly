// Bench-only migration runner. Runs the REAL gateway knex migrations against the bench DB.
// (App knexfile hardcodes port 5432 and loads .env, so we build the config here from env vars.)
import { createRequire } from 'node:module';
import path from 'node:path';
const root = process.env.BENCH_ROOT;
const require = createRequire(path.join(root, 'gateway', 'package.json'));
const knex = require('knex');
const db = knex({
  client: 'pg',
  connection: {
    host: process.env.DB_HOST || '127.0.0.1',
    port: Number(process.env.DB_PORT || 55432),
    database: process.env.DB_NAME || 'draftly',
    user: process.env.DB_USER || 'draftly',
    password: process.env.DB_PASSWORD,
  },
  migrations: {
    directory: path.join(root, 'gateway/src/infrastructure/database/migrations'),
    extension: 'ts',
    tableName: 'knex_migrations',
  },
});
try {
  const [batch, files] = await db.migrate.latest();
  console.log(`migrated batch ${batch}: ${files.length} files`);
} finally {
  await db.destroy();
}
