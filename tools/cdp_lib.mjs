import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), 'AppData/Local/ms-playwright/chromium-1161/chrome-win/chrome.exe');

export const sleep = (ms) => new Promise(r => setTimeout(r, ms));

export async function launchBrowser(opts = {}) {
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'poet-cdp-profile-'));
  const downloadDir = path.join(userDataDir, 'downloads');
  fs.mkdirSync(downloadDir, { recursive: true });

  const args = [
    '--headless=new',
    '--disable-gpu',
    '--no-sandbox',
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-dev-shm-usage',
    '--remote-debugging-port=0',
    `--user-data-dir=${userDataDir}`,
    '--window-size=1440,1000',
    'about:blank',
  ];

  const proc = spawn(CHROME, args, { stdio: ['ignore', 'pipe', 'pipe'] });
  let stderrBuf = '';
  proc.stderr.on('data', d => { stderrBuf += d.toString(); });

  // Wait for DevToolsActivePort file
  const portFile = path.join(userDataDir, 'DevToolsActivePort');
  let port = null;
  const t0 = Date.now();
  while (Date.now() - t0 < 20000) {
    if (fs.existsSync(portFile)) {
      const lines = fs.readFileSync(portFile, 'utf8').trim().split(/\r?\n/);
      if (lines[0]) { port = Number(lines[0]); break; }
    }
    await sleep(100);
  }
  if (!port) {
    try { proc.kill(); } catch {}
    throw new Error('Browser DevTools port not ready. stderr: ' + stderrBuf.slice(0, 1000));
  }

  // Get page target
  let target = null;
  for (let i = 0; i < 50; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      const list = await res.json();
      target = list.find(t => t.type === 'page');
      if (target) break;
    } catch {}
    await sleep(100);
  }
  if (!target) {
    proc.kill();
    throw new Error('No page target found');
  }

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });

  let msgId = 0;
  const pending = new Map();
  const eventHandlers = [];

  ws.addEventListener('message', (ev) => {
    let data;
    try { data = JSON.parse(typeof ev.data === 'string' ? ev.data : String(ev.data)); } catch { return; }
    if (data.id && pending.has(data.id)) {
      const { resolve, reject } = pending.get(data.id);
      pending.delete(data.id);
      if (data.error) reject(new Error(JSON.stringify(data.error)));
      else resolve(data.result);
    } else if (data.method) {
      for (const fn of eventHandlers) {
        try { fn(data.method, data.params || {}); } catch {}
      }
    }
  });

  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++msgId;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }

  const consoleErrors = [];
  const pageErrors = [];
  eventHandlers.push((method, params) => {
    if (method === 'Runtime.exceptionThrown') {
      const d = params.exceptionDetails || {};
      pageErrors.push((d.exception && d.exception.description) || d.text || JSON.stringify(d));
    } else if (method === 'Runtime.consoleAPICalled' && params.type === 'error') {
      const msg = (params.args || []).map(a => a.value !== undefined ? String(a.value) : (a.description || '')).join(' ');
      consoleErrors.push(msg);
    }
  });

  await send('Page.enable');
  await send('Runtime.enable');
  await send('Browser.setDownloadBehavior', {
    behavior: 'allow',
    downloadPath: downloadDir,
    eventsEnabled: true,
  }).catch(() => {});

  async function setViewport(width, height, mobile = false, dsf = 1) {
    await send('Emulation.setDeviceMetricsOverride', {
      width, height, deviceScaleFactor: dsf, mobile,
    });
  }

  async function goto(url) {
    await send('Page.navigate', { url });
    // Wait until document complete and POEMS_DATA loaded (or timeout)
    const start = Date.now();
    while (Date.now() - start < 20000) {
      const r = await evalJs(`document.readyState === 'complete' && !!window.POEMS_DATA`).catch(() => false);
      if (r) { await sleep(300); return; }
      await sleep(150);
    }
    await sleep(500);
  }

  async function evalJs(expression) {
    const res = await send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (res.exceptionDetails) {
      throw new Error('Eval exception: ' + JSON.stringify(res.exceptionDetails.exception?.description || res.exceptionDetails.text));
    }
    return res.result.value;
  }

  async function screenshot(filePath, fullPage = false) {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    let params = { format: 'png', fromSurface: true };
    if (fullPage) {
      const metrics = await send('Page.getLayoutMetrics');
      const contentSize = metrics.cssContentSize || metrics.contentSize;
      if (contentSize) {
        params.clip = { x: 0, y: 0, width: contentSize.width, height: Math.min(contentSize.height, 8000), scale: 1 };
        params.captureBeyondViewport = true;
      }
    }
    const res = await send('Page.captureScreenshot', params);
    fs.writeFileSync(filePath, Buffer.from(res.data, 'base64'));
    return filePath;
  }

  async function close() {
    try { ws.close(); } catch {}
    try { proc.kill('SIGKILL'); } catch {}
    await sleep(300);
    try { fs.rmSync(userDataDir, { recursive: true, force: true }); } catch {}
  }

  return { send, evalJs, screenshot, setViewport, goto, close, consoleErrors, pageErrors, downloadDir, userDataDir };
}
