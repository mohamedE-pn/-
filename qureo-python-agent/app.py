import asyncio, base64, os, sqlite3, secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from agent import CourseAgent
from browser import BrowserSession

DATA = Path(os.getenv('DATA_DIR','/data')); DATA.mkdir(parents=True, exist_ok=True)
DB = DATA/'progress.db'
browser = BrowserSession(); agent = CourseAgent(browser)
PORTAL = 'https://me-portal.qureo.education/login'

@asynccontextmanager
async def lifespan(app):
    await browser.start()
    with sqlite3.connect(DB) as db:
        db.execute('CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY, url TEXT, title TEXT, status TEXT, notes TEXT DEFAULT "", updated_at DATETIME DEFAULT CURRENT_TIMESTAMP)')
    try:
        await browser.navigate(PORTAL)
    except Exception as exc:
        print('QUREO initial navigation failed:', repr(exc), flush=True)
    yield
    await browser.close()

app = FastAPI(title='QUREO Python Agent', lifespan=lifespan)

def require_access(authorization: str | None = Header(default=None)):
    expected = os.getenv('ADMIN_TOKEN', '')
    supplied = authorization[7:] if authorization and authorization.startswith('Bearer ') else ''
    if not expected or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail='Unauthorized')

class Navigate(BaseModel):
    url: str
class Action(BaseModel):
    action: str
    selector: str
    value: str = ''

@app.get('/', response_class=HTMLResponse, dependencies=[Depends(require_access)])
@app.get('/embed', response_class=HTMLResponse, dependencies=[Depends(require_access)])
async def home():
    return '''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QUREO Agent</title><style>body{font-family:system-ui;background:#101827;color:#eef2ff;margin:0;padding:12px}section{background:#1d293b;padding:14px;border-radius:14px;margin:10px 0}button,input{padding:11px;border-radius:9px;border:0;margin:4px}button{background:#4f7cff;color:white}input{max-width:95%}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1220;padding:12px;border-radius:9px}img{width:100%;border-radius:10px}</style><h2>الوكيل الذكي QUREO</h2><p>المتصفح يبدأ تلقائيًا على بوابة QUREO. سجّل الدخول من الصفحة المعروضة.</p><section><button onclick="go()">فتح منصة QUREO</button><button onclick="inspect()">فحص الصفحة</button><button onclick="shot()">تحديث العرض</button><div><input id="url" value="https://me-portal.qureo.education/login"/><button onclick="nav()">انتقال</button></div><hr><input id="selector" placeholder="CSS selector"/><input id="value" placeholder="القيمة أو Enter"/><button onclick="act('fill')">كتابة</button><button onclick="act('click')">ضغط</button><button onclick="act('press')">تنفيذ Enter</button><p id="status">جارٍ تجهيز المتصفح...</p><img id="screen"/><pre id="out"></pre></section><script>async function api(path,body){let r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});let j=await r.json();if(!r.ok)throw Error(j.detail||r.status);return j}async function nav(){try{await api('/api/navigate',{url:document.querySelector('#url').value});document.querySelector('#status').textContent='تم فتح الصفحة';await shot()}catch(e){alert(e)}}async function go(){document.querySelector('#url').value='https://me-portal.qureo.education/login';await nav()}async function inspect(){try{let x=await api('/api/inspect');document.querySelector('#out').textContent=JSON.stringify(x,null,2);document.querySelector('#status').textContent='تم فحص الصفحة'}catch(e){alert(e)}}async function shot(){try{let x=await api('/api/screenshot');document.querySelector('#screen').src='data:image/png;base64,'+x.image;document.querySelector('#status').textContent='تم تحديث عرض المتصفح'}catch(e){alert(e)}}async function act(action){try{await api('/api/action',{action,selector:document.querySelector('#selector').value,value:document.querySelector('#value').value});document.querySelector('#status').textContent='تم تنفيذ الإجراء';await shot()}catch(e){alert(e)}}go().catch(e=>document.querySelector('#status').textContent='تعذر فتح QUREO: '+e.message);</script></html>'''

@app.post('/api/navigate', dependencies=[Depends(require_access)])
async def navigate(data: Navigate):
    try:
        await browser.navigate(data.url)
        return {'ok':True}
    except Exception as e:
        raise HTTPException(400,str(e))

@app.post('/api/action', dependencies=[Depends(require_access)])
async def action(data: Action):
    try:
        page = await browser.page()
        if not page.url.startswith('https://me-portal.qureo.education/'):
            raise HTTPException(400,'افتح بوابة QUREO أولاً')
        locator = page.locator(data.selector).first
        if data.action == 'fill': await locator.fill(data.value, timeout=10000)
        elif data.action == 'click': await locator.click(timeout=10000)
        elif data.action == 'press': await locator.press(data.value or 'Enter', timeout=10000)
        else: raise HTTPException(400,'إجراء غير مدعوم')
        return {'ok':True}
    except HTTPException: raise
    except Exception as e: raise HTTPException(400,str(e))

@app.get('/api/inspect', dependencies=[Depends(require_access)])
async def inspect():
    try:
        result = await agent.inspect_page()
        result['logged_in'] = ('login' not in result['url'].lower() and len(result['links']) > 0)
        return result
    except Exception as e:
        raise HTTPException(500,str(e))

@app.get('/api/screenshot', dependencies=[Depends(require_access)])
async def screenshot():
    try:
        return {'image':base64.b64encode(await browser.screenshot()).decode()}
    except Exception as e:
        raise HTTPException(500,str(e))

@app.get('/health')
async def health():
    return {'ok':True,'service':'qureo-python-agent'}
