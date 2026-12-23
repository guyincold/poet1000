// POST /api/like — 点赞 / 取消点赞（body: { rank: 1..1000, delta: 非零整数，单次绝对值<=10 }）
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
  if (context.request.method.toUpperCase() !== 'POST') {
    return new Response(JSON.stringify({ ok: false, error: 'method_not_allowed' }), {
      status: 405,
      headers: { ...JSON_HEADERS, Allow: 'POST' },
    });
  }
  if (!isSameOrigin(context.request)) return json({ ok: false, error: 'forbidden_origin' }, 403);

  const db = context.env && context.env.DB;
  if (!db) return json({ ok: false, error: 'database_not_bound' }, 503);

  const body = await context.request.json().catch(() => null);
  const rank = body && Number(body.rank);
  const delta = body && Number(body.delta);

  if (!Number.isInteger(rank) || rank < 1 || rank > 1000) {
    return json({ ok: false, error: 'invalid_rank' }, 400);
  }
  if (!Number.isInteger(delta) || delta === 0 || Math.abs(delta) > 10) {
    return json({ ok: false, error: 'invalid_delta' }, 400);
  }

  try {
    await db.prepare(
      'INSERT INTO poem_likes (rank, likes) VALUES (?1, MAX(0, ?2)) ' +
      'ON CONFLICT(rank) DO UPDATE SET likes = MAX(0, poem_likes.likes + ?2)'
    ).bind(rank, delta).run();

    const row = await db.prepare('SELECT likes FROM poem_likes WHERE rank = ?1').bind(rank).first();
    return json({ ok: true, rank, likes: row ? Math.max(0, Number(row.likes) || 0) : 0 });
  } catch (e) {
    return json({ ok: false, error: 'query_failed' }, 500);
  }
}
