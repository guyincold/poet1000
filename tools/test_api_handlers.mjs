import fs from 'node:fs';
import path from 'node:path';

// 通过 data: URL 以 ESM 方式载入云函数源码（不受根目录无 package.json type=module 影响）
async function loadFn(rel) {
  const code = fs.readFileSync(path.resolve(process.cwd(), rel), 'utf8');
  const mod = await import('data:text/javascript;base64,' + Buffer.from(code, 'utf8').toString('base64'));
  return mod.onRequest;
}

function createMockDB() {
  const likes = new Map();
  const stats = new Map([['visits', 0]]);
  return {
    prepare(sql) {
      const make = args => ({
        async all() {
          if (/SELECT rank, likes FROM poem_likes/i.test(sql)) {
            const rows = [];
            for (const [r, c] of likes.entries()) if (c > 0) rows.push({ rank: r, likes: c });
            return { results: rows };
          }
          return { results: [] };
        },
        async first() {
          if (/SELECT value FROM site_stats/i.test(sql)) {
            const k = args[0] !== undefined ? args[0] : 'visits';
            return stats.has(k) ? { value: stats.get(k) } : null;
          }
          if (/SELECT likes FROM poem_likes/i.test(sql)) {
            return likes.has(args[0]) ? { likes: likes.get(args[0]) } : null;
          }
          return null;
        },
        async run() {
          if (/INSERT INTO poem_likes/i.test(sql)) {
            const [rank, delta] = args;
            likes.set(rank, Math.max(0, (likes.get(rank) || 0) + delta));
          } else if (/INSERT INTO site_stats/i.test(sql)) {
            stats.set('visits', (stats.get('visits') || 0) + 1);
          }
          return { success: true };
        },
      });
      return { bind: (...args) => make(args), ...make([]) };
    },
  };
}

const onStats = await loadFn('functions/api/stats.js');
const onLike = await loadFn('functions/api/like.js');
const onVisit = await loadFn('functions/api/visit.js');

const db = createMockDB();
const env = { DB: db };
const BASE = 'https://poet1000.pages.dev';

function ctx(pathname, method = 'GET', body, headers = {}) {
  return {
    env,
    request: new Request(BASE + pathname, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json', ...headers } : headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  };
}

let passed = 0, failed = 0;
function check(name, cond, extra = '') {
  if (cond) { passed++; console.log('PASS ', name); }
  else { failed++; console.log('FAIL ', name, extra); }
}

let r = await onStats(ctx('/api/stats'));
let j = await r.json();
check('initial stats ok with 0 visits & empty likes', r.status === 200 && j.ok && j.visits === 0 && Object.keys(j.likes).length === 0);

r = await onLike(ctx('/api/like', 'POST', { rank: 20, delta: 1 }));
j = await r.json();
check('like rank 20 +1 -> 1', j.ok && j.likes === 1, JSON.stringify(j));

r = await onLike(ctx('/api/like', 'POST', { rank: 20, delta: 1 }));
j = await r.json();
check('like rank 20 +1 -> 2', j.ok && j.likes === 2);

r = await onLike(ctx('/api/like', 'POST', { rank: 20, delta: -5 }));
j = await r.json();
check('unlike beyond zero clamps to 0', j.ok && j.likes === 0);

r = await onStats(ctx('/api/stats'));
j = await r.json();
check('stats omits zero-count likes', !('20' in j.likes));

for (const bad of [{ rank: 0, delta: 1 }, { rank: 1001, delta: 1 }, { rank: 2.5, delta: 1 }, { rank: 'abc', delta: 1 }]) {
  r = await onLike(ctx('/api/like', 'POST', bad));
  check('rejects invalid rank ' + JSON.stringify(bad), r.status === 400);
}
for (const bad of [{ rank: 1, delta: 0 }, { rank: 1, delta: 99 }, { rank: 1, delta: 'x' }]) {
  r = await onLike(ctx('/api/like', 'POST', bad));
  check('rejects invalid delta ' + JSON.stringify(bad), r.status === 400);
}

r = await onLike(ctx('/api/like', 'GET'));
check('GET /api/like returns 405', r.status === 405);

r = await onLike(ctx('/api/like', 'POST', { rank: 1, delta: 1 }, { Origin: 'https://evil.example' }));
check('cross-origin POST /api/like rejected with 403', r.status === 403);

r = await onLike(ctx('/api/like', 'POST', { rank: 1, delta: 1 }, { Origin: BASE }));
check('same-origin POST /api/like allowed', r.status === 200);
await onLike(ctx('/api/like', 'POST', { rank: 1, delta: -1 }, { Origin: BASE }));

r = await onVisit(ctx('/api/visit', 'POST', {}));
j = await r.json();
check('visit POST increments to 1', j.ok && j.visits === 1);
r = await onVisit(ctx('/api/visit', 'POST', {}));
j = await r.json();
check('visit POST increments to 2', j.ok && j.visits === 2);
r = await onVisit(ctx('/api/visit', 'GET'));
j = await r.json();
check('visit GET reads without incrementing', j.ok && j.visits === 2);

r = await onVisit({ env: {}, request: new Request(BASE + '/api/visit', { method: 'POST' }) });
check('missing DB binding returns 503 JSON instead of crashing', r.status === 503);

console.log(`\nAPI HANDLER SUMMARY: ${passed} passed, ${failed} failed`);
process.exitCode = failed ? 1 : 0;
