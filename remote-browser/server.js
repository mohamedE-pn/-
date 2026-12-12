const express = require('express');
const http = require('http');
const { WebSocketServer } = require('ws');
const { chromium } = require('playwright');

const KEY = process.env.ACCESS_KEY || '';
const HOME = process.env.HOME_URL || 'https://me-portal.qureo.education/login';
const KEYS = (process.env.GEMINI_API_KEYS || '').split(',').map(s => s.trim()).filter(Boolean);
const PROFILE = process.env.PROFILE_DIR || '/config/chromium-profile';

let context;
let activeId = null;
let screenshotTimer = null;
let screenshotBusy = false;
let screenshotFrames = 0;
let nextId = 1;
let keyIndex = 0;
const tabs = new Map();
const pageIds = new WeakMap();

const app = express();
app.disable('x-powered-by');
app.use(express.json({ limit: '32kb' }));
// Prevent stale Scramjet UI/service-worker assets from keeping the old proxy page alive.
app.use((req, res, next) => {
  res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate');
  res.setHeader('Pragma', 'no-cache');
  res.setHeader('Expires', '0');
  next();
});
const retireOldWorker = (_req, res) => res.type('application/javascript').send(
  "self.addEventListener('install',e=>self.skipWaiting());" +
  "self.addEventListener('activate',e=>e.waitUntil((async()=>{await self.registration.unregister();const cs=await self.clients.matchAll({type:'window'});for(const c of cs)await c.navigate(c.url)})()));"
);
app.get('/sw.js', retireOldWorker);
app.get('/register-sw.js', (_req, res) => res.type('application/javascript').send("/* legacy registration disabled */"));
app.use(express.static('public', { extensions: ['html'], setHeaders: res => {
  res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
} }));
app.get('/health', (_req, res) => res.status(200).json({ ok: true, service: 'qureo-browser' }));
app.get('/api/status', (req, res) => {
  if (!authorized(req)) return res.status(401).json({ error: 'Unauthorized' });
  res.json({ ok: true, browserReady: !!context, tabs: tabs.size, aiReady: KEYS.length > 0 });
});

const server = http.createServer(app);
const wss = new WebSocketServer({ noServer: true });
function authorized(req) {
  if (!KEY) return false;
  const header = req.headers['x-key'];
  const query = req.url ? new URL(req.url, 'http://localhost').searchParams.get('k') : '';
  return header === KEY || query === KEY;
}
server.on('upgrade', (req, socket, head) => {
  if (!authorized(req)) { socket.write('HTTP/1.1 401 Unauthorized\r\n\r\n'); socket.destroy(); return; }
  wss.handleUpgrade(req, socket, head, ws => wss.emit('connection', ws));
});

function broadcast(data) {
  for (const client of wss.clients) if (client.readyState === 1) client.send(data);
}
function fixUrl(value) {
  const input = String(value || '').trim();
  if (!input) return HOME;
  if (/^https?:\/\//i.test(input)) return input;
  if (/^[^\s]+\.[^\s]+$/.test(input)) return 'https://' + input;
  return 'https://www.google.com/search?q=' + encodeURIComponent(input);
}
async function sendTabs() {
  const list = [];
  for (const [id, page] of tabs) {
    try { list.push({ id, title: (await page.title()) || page.url(), url: page.url() }); }
    catch { /* A tab may be closing. */ }
  }
  broadcast(JSON.stringify({ t: 'tabs', tabs: list, active: activeId }));
}
async function activate(id) {
  const page = tabs.get(Number(id));
  if (!page || page.isClosed()) return;
  if (screenshotTimer) { clearInterval(screenshotTimer); screenshotTimer = null; }
  activeId = Number(id);
  try {
    await page.bringToFront();
    // Use Playwright screenshots instead of CDP screencast: this is more reliable
    // in headless Chromium containers and sends actual rendered frames to mobile clients.
    const capture = async () => {
      if (screenshotBusy || tabs.get(activeId) !== page || page.isClosed()) return;
      screenshotBusy = true;
      try {
        const frame = await page.screenshot({ type: 'jpeg', quality: 70, timeout: 15000, animations: 'disabled' });
        screenshotFrames++;
        if (wss.clients.size) broadcast(frame);
      } catch (error) {
        console.error('Screenshot capture error:', error.message);
      } finally { screenshotBusy = false; }
    };
    await capture();
    screenshotTimer = setInterval(capture, 700);
  } catch (error) {
    console.error('Screenshot startup error:', error.message);
  }
  await sendTabs();
}
function addTab(page) {
  if (pageIds.has(page)) return;
  const id = nextId++;
  pageIds.set(page, id);
  tabs.set(id, page);
  page.on('close', async () => {
    tabs.delete(id);
    if (activeId === id) {
      activeId = tabs.size ? [...tabs.keys()].at(-1) : null;
      if (activeId !== null) await activate(activeId);
      else { if (screenshotTimer) { clearInterval(screenshotTimer); screenshotTimer = null; } await sendTabs(); }
    } else await sendTabs();
  });
  page.on('framenavigated', frame => { if (frame === page.mainFrame()) sendTabs(); });
  page.on('load', sendTabs);
  page.on('domcontentloaded', sendTabs);
  if (activeId === null) activate(id).catch(() => {});
  else sendTabs();
}

wss.on('connection', ws => {
  console.log('Remote browser websocket connected');
  ws.send(JSON.stringify({ t: 'status', connected: true, frames: screenshotFrames }));
  ws.on('close', () => console.log('Remote browser websocket disconnected'));
  sendTabs();
  if (activeId !== null) activate(activeId).catch(() => {});
  ws.on('message', async raw => {
    let message;
    try { message = JSON.parse(raw.toString()); } catch { return; }
    let page = tabs.get(activeId);
    try {
      switch (message.t) {
        case 'status':
          ws.send(JSON.stringify({ t: 'status', connected: true, frames: screenshotFrames, active: activeId }));
          break;
        case 'new': {
          const next = await context.newPage();
          if (message.url) await next.goto(fixUrl(message.url), { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {});
          break;
        }
        case 'switch': await activate(message.id); break;
        case 'close': await tabs.get(Number(message.id))?.close(); break;
        case 'go': if (page && !page.isClosed()) await page.goto(fixUrl(message.url), { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {}); break;
        case 'back': if (page && !page.isClosed()) await page.goBack().catch(() => {}); break;
        case 'fwd': if (page && !page.isClosed()) await page.goForward().catch(() => {}); break;
        case 'reload': if (page && !page.isClosed()) await page.reload().catch(() => {}); break;
        case 'click': if (page && !page.isClosed()) await page.mouse.click(Number(message.x), Number(message.y)); break;
        case 'wheel': if (page && !page.isClosed()) await page.mouse.wheel(0, Math.max(-1200, Math.min(1200, Number(message.dy) || 0))); break;
        case 'text': if (page && !page.isClosed()) await page.keyboard.insertText(String(message.s || '').slice(0, 2000)); break;
        case 'key': if (page && !page.isClosed()) await page.keyboard.press(String(message.k || 'Enter')); break;
      }
    } catch (error) { console.error('Browser command failed:', error.message); }
    await sendTabs();
  });
});

app.post('/api/gemini', async (req, res) => {
  if (!authorized(req)) return res.status(401).json({ error: 'Unauthorized' });
  if (!KEYS.length) return res.status(503).json({ error: 'مساعد الذكاء الاصطناعي غير مفعّل بعد؛ أضف GEMINI_API_KEYS في Railway.' });
  const page = tabs.get(activeId);
  if (!page || page.isClosed()) return res.status(409).json({ error: 'افتح صفحة في المتصفح أولًا.' });
  const question = String(req.body?.q || '').trim().slice(0, 3000);
  if (!question) return res.status(400).json({ error: 'اكتب سؤالك أولًا.' });
  let snapshot = { url: page.url(), title: '', text: '', fields: [] };
  try {
    snapshot = await page.evaluate(() => ({
      url: location.href,
      title: document.title,
      text: (document.body?.innerText || '').slice(0, 14000),
      fields: [...document.querySelectorAll('input:not([type=password]),textarea,select')].slice(0, 30).map(e => ({
        type: e.tagName.toLowerCase(), label: e.getAttribute('aria-label') || e.placeholder || e.name || '',
        value: e.value || '', options: e.tagName === 'SELECT' ? [...e.options].slice(0, 12).map(o => o.text) : []
      }))
    }));
  } catch {}
  const prompt = [
    'أنت مساعد تعليمي عربي داخل متصفح QUREO.',
    'حلّل محتوى الصفحة والسؤال، واشرح الحل بوضوح وباختصار. إذا لم تكفِ المعلومات فاطلب صورة أو نصًا أوضح ولا تخمّن.',
    'لا تطلب كلمة المرور أو رموز الدخول. لا تحاول تجاوز CAPTCHA أو أنظمة الحماية.',
    'لا تنفّذ إرسالًا أو تغييرًا في حساب الطالب؛ قدّم الحل والشرح فقط ليقرره الطالب بنفسه.',
    'بيانات الصفحة:', JSON.stringify(snapshot),
    'طلب الطالب:', question
  ].join('\n');
  for (let attempt = 0; attempt < KEYS.length; attempt++) {
    const apiKey = KEYS[keyIndex++ % KEYS.length];
    try {
      const response = await fetch('https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=' + encodeURIComponent(apiKey), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ contents: [{ parts: [{ text: prompt }] }] }),
        signal: AbortSignal.timeout(30000)
      });
      const data = await response.json();
      const answer = data.candidates?.[0]?.content?.parts?.map(part => part.text || '').join('\n').trim();
      if (response.ok && answer) return res.json({ text: answer });
      console.error('Gemini response:', response.status, data.error?.status || 'no candidate');
    } catch (error) { console.error('Gemini request failed:', error.message); }
  }
  return res.status(502).json({ error: 'تعذر الوصول إلى مساعد الذكاء الاصطناعي. تحقق من مفاتيح Gemini في Railway.' });
});

async function start() {
  if (!KEY) console.warn('ACCESS_KEY is not set; browser websocket/API access will remain locked.');
  context = await chromium.launchPersistentContext(PROFILE, {
    headless: true, viewport: { width: 1280, height: 800 },
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-blink-features=AutomationControlled']
  });
  context.on('page', addTab);
  for (const page of context.pages()) addTab(page);
  if (!tabs.size) {
    const page = await context.newPage();
    addTab(page);
  }
  const first = tabs.get(activeId) || [...tabs.values()][0];
  if (first && first.url() === 'about:blank') await first.goto(HOME, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {});
  const port = Number(process.env.PORT || 3000);
  server.listen(port, '0.0.0.0', () => console.log('QUREO remote browser listening on', port));
}
start().catch(error => { console.error('Browser startup failed:', error); process.exit(1); });
