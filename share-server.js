/**
 * 千首名篇 · 零依赖局域网分享小服务器（需本机装有 Node.js，无需 npm install）
 * 用法：node share-server.js [端口，默认 8080]
 * 同一 Wi-Fi / 局域网下的朋友，用手机或电脑浏览器打开终端里显示的网址即可一起看。
 */
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

const ROOT = __dirname;
const PORT = Number(process.argv[2]) || 8080;

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.ico': 'image/x-icon',
  '.txt': 'text/plain; charset=utf-8',
};

// 局域网分享模式下同样支持点赞与到访人数（保存在本机 .lan-social.json，不对外上传）
const SOCIAL_FILE = path.join(ROOT, '.lan-social.json');
function loadLanSocial() {
  try {
    const j = JSON.parse(fs.readFileSync(SOCIAL_FILE, 'utf8'));
    return { visits: Number(j.visits) || 0, likes: (j.likes && typeof j.likes === 'object') ? j.likes : {} };
  } catch (e) {
    return { visits: 0, likes: {} };
  }
}
function saveLanSocial(data) {
  try {
    const tmp = SOCIAL_FILE + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify(data), 'utf8');
    fs.renameSync(tmp, SOCIAL_FILE);
  } catch (e) { /* 写盘失败时保留内存计数 */ }
}
function sendJson(res, data, status = 200) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(data));
}

const server = http.createServer((req, res) => {
  try {
    const urlPath = decodeURIComponent((req.url || '/').split('?')[0].split('#')[0]);
    const method = (req.method || 'GET').toUpperCase();

    if (urlPath.startsWith('/api/')) {
      let raw = '';
      req.on('data', chunk => {
        raw += chunk;
        if (raw.length > 8192) { raw = ''; req.destroy(); }
      });
      req.on('end', () => {
        const social = loadLanSocial();
        if (urlPath === '/api/stats' && (method === 'GET' || method === 'HEAD')) {
          sendJson(res, { ok: true, visits: social.visits, likes: social.likes });
        } else if (urlPath === '/api/visit' && (method === 'GET' || method === 'POST')) {
          if (method === 'POST') { social.visits += 1; saveLanSocial(social); }
          sendJson(res, { ok: true, visits: social.visits });
        } else if (urlPath === '/api/like' && method === 'POST') {
          let body = {};
          try { body = JSON.parse(raw || '{}'); } catch (e) {}
          const rank = Number(body.rank);
          const delta = Number(body.delta);
          if (!Number.isInteger(rank) || rank < 1 || rank > 1000 || !Number.isInteger(delta) || delta === 0 || Math.abs(delta) > 10) {
            sendJson(res, { ok: false, error: 'bad_request' }, 400);
            return;
          }
          const cur = Math.max(0, (Number(social.likes[rank]) || 0) + delta);
          social.likes[rank] = cur;
          saveLanSocial(social);
          sendJson(res, { ok: true, rank, likes: cur });
        } else {
          sendJson(res, { ok: false, error: 'not_found' }, 404);
        }
      });
      return;
    }

    const rel = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
    const fullPath = path.resolve(ROOT, rel);

    // 防止路径穿越到项目目录之外
    if (!fullPath.startsWith(ROOT + path.sep) && fullPath !== ROOT) {
      res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Forbidden');
      return;
    }

    fs.stat(fullPath, (err, stat) => {
      if (err || !stat.isFile()) {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Not Found');
        return;
      }
      const ext = path.extname(fullPath).toLowerCase();
      res.writeHead(200, {
        'Content-Type': MIME[ext] || 'application/octet-stream',
        'Cache-Control': 'no-cache',
      });
      fs.createReadStream(fullPath).pipe(res);
    });
  } catch (e) {
    res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Bad Request');
  }
});

server.listen(PORT, '0.0.0.0', () => {
  const nets = os.networkInterfaces();
  const ips = [];
  for (const name of Object.keys(nets)) {
    for (const net of nets[name] || []) {
      if (net.family === 'IPv4' && !net.internal) ips.push(net.address);
    }
  }
  console.log('============================================================');
  console.log('  「千首名篇」局域网分享已开启！（保持本窗口不要关闭）');
  console.log('------------------------------------------------------------');
  console.log(`  本机预览：http://localhost:${PORT}/`);
  console.log('  同一 Wi-Fi / 局域网下，朋友用浏览器打开：');
  if (ips.length) {
    for (const ip of ips) console.log(`      http://${ip}:${PORT}/`);
  } else {
    console.log('      （未检测到局域网 IP，请查看本机网络设置）');
  }
  console.log('------------------------------------------------------------');
  console.log('  小提示：指定某一首一起读，可在网址后加 #p-名次，例如：');
  if (ips[0]) console.log(`      http://${ips[0]}:${PORT}/#p-20`);
  console.log('  若朋友打不开，请在 Windows 防火墙弹窗中勾选「专用网络允许」。');
  console.log('  关闭分享：直接关闭本窗口，或按 Ctrl + C。');
  console.log('============================================================');
});

server.on('error', (err) => {
  if (err.code === 'EADDRINUSE') {
    console.error(`端口 ${PORT} 已被占用，请换个端口重试，例如：node share-server.js 8081`);
  } else {
    console.error('服务器启动失败：', err.message);
  }
  process.exit(1);
});
