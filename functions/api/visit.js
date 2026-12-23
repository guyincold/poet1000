// POST /api/visit — 新访客到访计数 +1（前端用 localStorage 保证同一浏览器只上报一次）
// GET /api/visit — 只读取当前到访人数，不增加计数
const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

function isSameOrigin(request) {
  const origin = request.headers.get('Origin');
  if (!origin) return true;
  try {
    return new URL(origin).host === new URL(request.url).host;
  } catch (e) {
    return false;
  }
}

export async function onRequest(context) {
  const method = context.request.method.toUpperCase();
  if (method !== 'POST' && method !== 'GET') {
    return new Response(JSON.stringify({ ok: false, error: 'method_not_allowed' }), {
      status: 405,
      headers: { ...JSON_HEADERS, Allow: 'GET, POST' },
    });
  }
  if (method === 'POST' && !isSameOrigin(context.request)) {
    return json({ ok: false, error: 'forbidden_origin' }, 403);
  }

  const db = context.env && context.env.DB;
  if (!db) return json({ ok: false, error: 'database_not_bound' }, 503);

  try {
    if (method === 'POST') {
      await db.prepare(
        "INSERT INTO site_stats (key, value) VALUES ('visits', 1) " +
        'ON CONFLICT(key) DO UPDATE SET value = site_stats.value + 1'
      ).run();
    }
    const row = await db.prepare("SELECT value FROM site_stats WHERE key = 'visits'").first();
    return json({ ok: true, visits: row ? Math.max(0, Number(row.value) || 0) : 0 });
  } catch (e) {
    return json({ ok: false, error: 'query_failed' }, 500);
  }
}
