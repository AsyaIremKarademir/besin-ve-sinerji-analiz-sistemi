import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { DatabaseSync } from 'node:sqlite';

registerHooks({
  resolve(specifier, context, next) {
    if (specifier.startsWith('.') && !/\.\w+$/.test(specifier)) return next(`${specifier}.ts`, context);
    return next(specifier, context);
  },
});

const api = {};
for (const name of ['api', 'meals', 'day', 'history', 'week'])
  Object.assign(api, await import(`../src/core/${name}.ts`));
const { forgetSession } = await import('../src/core/chat-session.ts');
const { USER_MIGRATIONS } = await import('../src/db/user-schema.ts');

function wrap(db) {
  return {
    getAllAsync: async (source, params) => db.prepare(source).all(...params),
    getFirstAsync: async (source, params) => db.prepare(source).get(...params) ?? null,
    runAsync: async (source, params) => {
      const { changes, lastInsertRowid } = db.prepare(source).run(...params);
      return { changes: Number(changes), lastInsertRowId: Number(lastInsertRowid) };
    },
    withTransactionAsync: async (task) => {
      db.exec('BEGIN');
      try {
        await task();
        db.exec('COMMIT');
      } catch (e) {
        db.exec('ROLLBACK');
        throw e;
      }
    },
  };
}

const user = new DatabaseSync(':memory:');
user.exec('PRAGMA foreign_keys = ON');
for (const migration of USER_MIGRATIONS) user.exec(migration);
const catalog = new DatabaseSync(new URL('../assets/data/katalog.db', import.meta.url), { readOnly: true });
const databases = { catalog: wrap(catalog), user: wrap(user) };

console.warn = () => {};

api.newChat = async (_, profileId) => {
  forgetSession(profileId);
  return { ok: true };
};
api.rows = ({ user }, source, params = []) => user.getAllAsync(source, params);

const results = [];
for (const [name, ...args] of JSON.parse(readFileSync(0, 'utf-8'))) {
  try {
    results.push({ ok: await api[name](databases, ...args.map((a) => a ?? undefined)) });
  } catch (e) {
    if (typeof e.status !== 'number') throw e;
    results.push({ error: e.message, status: e.status });
  }
}
process.stdout.write(JSON.stringify(results));
