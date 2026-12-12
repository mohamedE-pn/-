import asyncio, base64, hmac, os, sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from agent import CourseAgent
from browser import BrowserSession

DATA = Path(os.getenv('DATA_DIR','/data')); DATA.mkdir(parents=True, exist_ok=True)
DB = DATA/'progress.db'
ADMIN_TOKEN = os.getenv('ADMIN_TOKEN', '')
browser = BrowserSession(); agent = CourseAgent(browser)

@asynccontextmanager
async def lifespan(app):
    await browser.start()
    with sqlite3.connect(DB) as db:
        db.execute('CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY, url TEXT, title TEXT, status TEXT, notes TEXT DEFAULT "", updated_at DATETIME DEFAULT CURRENT_TIMESTAMP)')
    yield
    await browser.close()
app = FastAPI(title='QUREO Python Agent', lifespan=lifespan)

@app.middleware('http')
async def protect_api(request: Request, call_next):
    if request.url.path.startswith('/api/'):
        supplied = request.headers.get('authorization', '')
        expected = 'Bearer ' + ADMIN_TOKEN
        if not ADMIN_TOKEN or not hmac.compare_digest(supplied, expected):
            return JSONResponse({'detail':'مفتاح الدخول غير صحيح'}, status_code=401)
    return await call_next(request)

class Navigate(BaseModel): url: str
class Action(BaseModel):
    action: str
    selector: str
    value: str = ''

@app.get('/', response_class=HTMLResponse)
async def home():
    return '''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QUREO Python Agent</title><style>body{font-family:system-ui;background:#101827;color:#eef2ff;max-width:900px;margin:30px auto;padding:16px}section{background:#1d293b;padding:18px;border-radius:14px;margin:14px 0}button,input{padding:12px;border-radius:9px;border:0;margin:5px}button{background:#4f7cff;color:white}input{width:min(65%,520px)}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0b1220;padding:12px;border-radius:9px}</style><h1>QUREO Python Agent</h1><p>أدخل مفتاح الوصول، ثم افتح بوابة QUREO. سجّل الدخول بنفسك؛ الجلسة تُحفظ على السيرفر.</p><section><input id="token" type="password" placeholder="مفتاح الوصول"/><button onclick="save()">حفظ المفتاح</button><hr><button onclick="go()">فتح صفحة تسجيل الدخول</button><button onclick="inspect()">فحص الصفحة الحالية</button><button onclick="shot()">تحديث صورة المتصفح</button><div><input id="url" value="https://me-portal.qureo.education/login"/><button onclick="nav()">انتقال</button></div><hr><p>التحكم في عناصر صفحة QUREO (بعد فحص الصفحة):</p><input id="selector" placeholder="CSS selector مثل input[name=email]"/><input id="value" placeholder="النص أو القيمة"/><button onclick="act('fill')">كتابة</button><button onclick="act('click')">ضغط</button><button onclick="act('press')">مفتاح Enter</button><p id="status">جاهز</p><img id="screen" style="width:100%;border-radius:10px"/><pre id="out"></pre></section><script>function save(){sessionStorage.setItem('qtoken',document.querySelector('#token').value);document.querySelector('#token').value='';document.querySelector('#status').textContent='تم حفظ المفتاح في الجلسة الحالية'}async function api(path,body){let key=sessionStorage.getItem('qtoken')||'';let r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','Authorization':'Bearer '+key},body:body?JSON.stringify(body):undefined});let j=await r.json();if(!r.ok)throw Error(j.detail||r.status);return j}async function nav(){try{await api('/api/navigate',{url:document.querySelector('#url').value});document.querySelector('#status').textContent='تم فتح الصفحة';await shot()}catch(e){alert(e)}}async function go(){document.querySelector('#url').value='https://me-portal.qureo.education/login';await nav()}async function inspect(){try{let x=await api('/api/inspect');document.querySelector('#out').textContent=JSON.stringify(x,null,2);document.querySelector('#status').textContent=x.logged_in?'تم رصد جلسة محتملة':'لم يتم تأكيد تسجيل الدخول'}catch(e){alert(e)}}async function shot(){try{let x=await api('/api/screenshot');document.querySelector('#screen').src='data:image/png;base64,'+x.image}catch(e){alert(e)}}async function act(action){try{let x=await api('/api/action',{action,selector:document.querySelector('#selector').value,value:document.querySelector('#value').value});document.querySelector('#status').textContent='تم تنفيذ الإجراء';await shot()}catch(e){alert(e)}}</script></html>'''

@app.post('/api/navigate')
async def navigate(data: Navigate):
    try: await browser.navigate(data.url); return {'ok':True}
    except Exception as e: raise HTTPException(400,str(e))

@app.post('/api/action')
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

@app.get('/api/inspect')
async def inspect():
    try:
        result = await agent.inspect_page()
        result['logged_in'] = ('login' not in result['url'].lower() and len(result['links']) > 0)
        return result
    except Exception as e: raise HTTPException(500,str(e))

@app.get('/api/screenshot')
async def screenshot():
    try: return {'image':base64.b64encode(await browser.screenshot()).decode()}
    except Exception as e: raise HTTPException(500,str(e))

@app.get('/health')
async def health(): return {'ok':True,'service':'qureo-python-agent'}
