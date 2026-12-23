// GET /api/stats — 一次返回全站到访人数与所有获赞诗词计数
const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

export async function onRequest(context) {
  const method = context.request.method.toUpperCase();
  if (method !== 'GET' && method !== 'HEAD') {
    return new Response(JSON.stringify({ ok: false, error: 'method_not_allowed' }), {
      status: 405,
      headers: { ...JSON_HEADERS, Allow: 'GET' },
    });
  }

  const db = context.env && context.env.DB;
  if (!db) return json({ ok: false, error: 'database_not_bound' }, 503);

  try {
    const likesRes = await db.prepare('SELECT rank, likes FROM poem_likes WHERE likes > 0').all();
    const likes = {};
    for (const row of (likesRes && likesRes.results) || []) {
      const r = Number(row.rank);
      const c = Number(row.likes);
      if (r >= 1 && r <= 1000 && c > 0) likes[String(r)] = c;
    }

    const visitRow = await db.prepare("SELECT value FROM site_stats WHERE key = 'visits'").first();
    const visits = visitRow ? Math.max(0, Number(visitRow.value) || 0) : 0;

    return json({ ok: true, visits, likes });
  } catch (e) {
    return json({ ok: false, error: 'query_failed' }, 500);
  }
}
