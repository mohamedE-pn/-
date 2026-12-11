const express=require('express'),http=require('http'),{WebSocketServer}=require('ws'),{chromium}=require('playwright');
const KEY=process.env.ACCESS_KEY||'';
const HOME=process.env.HOME_URL||'https://sprix-portal.com/';
const KEYS=(process.env.GEMINI_API_KEYS||'').split(',').map(s=>s.trim()).filter(Boolean);
let ki=0,ctx=null,active=null,cdp=null,nextId=1,ready=false,startError=null;
const tabs=new Map();
const app=express();
const allowedOrigins=(process.env.ALLOWED_ORIGINS||'').split(',').map(s=>s.trim()).filter(Boolean);
app.use((req,res,next)=>{const origin=req.headers.origin;if(origin&&allowedOrigins.includes(origin))res.setHeader('Access-Control-Allow-Origin',origin);res.setHeader('Vary','Origin');res.setHeader('Access-Control-Allow-Headers','Content-Type,X-Key');res.setHeader('Access-Control-Allow-Methods','GET,POST,OPTIONS');if(req.method==='OPTIONS')return res.sendStatus(204);next()});
app.use(express.json({limit:'1mb'}));
app.use(express.static('public'));
app.get('/health',(req,res)=>res.status(ready?200:503).json({ok:ready,starting:!ready,error:startError}));
app.get('/api/status',(req,res)=>res.json({ready,home:HOME,error:startError}));
const server=http.createServer(app);
const wss=new WebSocketServer({noServer:true,maxPayload:1024*1024});
server.on('upgrade',(req,sock,head)=>{
  const k=new URL(req.url,'http://localhost').searchParams.get('k')||'';
  if(KEY&&k!==KEY){sock.write('HTTP/1.1 401 Unauthorized\r\n\r\n');sock.destroy();return}
  wss.handleUpgrade(req,sock,head,ws=>wss.emit('connection',ws));
});
const broadcast=d=>wss.clients.forEach(c=>c.readyState===1&&c.send(d));
const fixUrl=u=>/^https?:\/\//i.test(u)?u:(/^[^\s]+\.[^\s]+$/.test(u)?'https://'+u:'https://www.google.com/search?q='+encodeURIComponent(u));
async function sendTabs(){
  const list=[];
  for(const [id,p] of tabs){let t='';try{t=await p.title()}catch{}list.push({id,title:t||p.url(),url:p.url()})}
  broadcast(JSON.stringify({t:'tabs',tabs:list,active}));
}
async function activate(id){
  if(!ctx)return;
  if(cdp){try{await cdp.send('Page.stopScreencast');await cdp.detach()}catch{}cdp=null}
  active=id;const p=tabs.get(id);if(!p)return;
  await p.bringToFront().catch(()=>{});
  const s=await ctx.newCDPSession(p);cdp=s;
  s.on('Page.screencastFrame',f=>{broadcast(Buffer.from(f.data,'base64'));s.send('Page.screencastFrameAck',{sessionId:f.sessionId}).catch(()=>{})});
  await s.send('Page.startScreencast',{format:'jpeg',quality:55,maxWidth:1280,maxHeight:900});
  sendTabs();
}
function addTab(p){
  const id=nextId++;tabs.set(id,p);
  p.on('close',async()=>{
    tabs.delete(id);
    if(!tabs.size){try{if(ctx)await ctx.newPage()}catch{}return}
    if(active===id)await activate([...tabs.keys()].pop());else sendTabs();
  });
  p.on('framenavigated',f=>{if(f===p.mainFrame())sendTabs()});
  p.on('load',sendTabs);p.on('domcontentloaded',sendTabs);
  activate(id).catch(()=>{});
}
wss.on('connection',ws=>{
  ws.send(JSON.stringify({t:'status',ready,home:HOME}));
  sendTabs();if(active)activate(active).catch(()=>{});
  ws.on('message',async raw=>{
    let m;try{m=JSON.parse(raw)}catch{return}
    const p=tabs.get(active);
    try{
      if(!ready||!ctx){ws.send(JSON.stringify({t:'error',message:'المتصفح ما زال يبدأ التشغيل'}));return}
      switch(m.t){
        case 'new':{const np=await ctx.newPage();await np.goto(m.url?fixUrl(m.url):HOME,{waitUntil:'domcontentloaded',timeout:45000}).catch(()=>{});break}
        case 'switch':await activate(Number(m.id));break;
        case 'close':await tabs.get(Number(m.id))?.close();break;
        case 'go':if(p)await p.goto(fixUrl(m.url),{waitUntil:'domcontentloaded',timeout:45000}).catch(()=>{});break;
        case 'back':if(p)await p.goBack({waitUntil:'domcontentloaded',timeout:30000}).catch(()=>{});break;
        case 'fwd':if(p)await p.goForward({waitUntil:'domcontentloaded',timeout:30000}).catch(()=>{});break;
        case 'reload':if(p)await p.reload({waitUntil:'domcontentloaded',timeout:45000}).catch(()=>{});break;
        case 'click':if(p)await p.mouse.click(m.x,m.y);break;
        case 'wheel':if(p)await p.mouse.wheel(0,m.dy);break;
        case 'text':if(p&&typeof m.s==='string')await p.keyboard.insertText(m.s.slice(0,2000));break;
        case 'key':if(p&&typeof m.k==='string')await p.keyboard.press(m.k);break;
      }
    }catch(e){try{ws.send(JSON.stringify({t:'error',message:e.message||'تعذر تنفيذ الأمر'}))}catch{}}
  });
});
app.post('/api/gemini',async(req,res)=>{
  if(KEY&&req.get('x-key')!==KEY)return res.status(401).json({error:'مفتاح الدخول غير صحيح'});
  if(!KEYS.length)return res.json({error:'أضف GEMINI_API_KEYS في متغيرات Railway'});
  const p=tabs.get(active);let page='';
  try{page=await p.evaluate(()=>document.body.innerText.slice(0,12000))}catch{}
  const prompt=`أنت مساعد داخل متصفح. الصفحة المفتوحة: ${p?p.url():''}\nمحتواها:\n${page}\n\nسؤال المستخدم: ${String(req.body.q||'').slice(0,2000)}\nأجب بالعربية باختصار.`;
  for(let i=0;i<KEYS.length;i++){
    const k=KEYS[ki++%KEYS.length];
    try{
      const r=await fetch(`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${k}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contents:[{parts:[{text:prompt}]}]})});
      const j=await r.json();const t=j.candidates?.[0]?.content?.parts?.map(x=>x.text).join('');
      if(t)return res.json({text:t});
    }catch{}
  }
  res.json({error:'تعذر الاتصال بجيميناي، تحقق من المفاتيح'});
});
// Open the HTTP listener before launching Chromium so Railway can reach the service during browser startup.
server.listen(process.env.PORT||3000,'0.0.0.0',()=>{
  (async()=>{
    try{
      ctx=await chromium.launchPersistentContext(process.env.PROFILE_DIR||'/config/profile',{headless:true,viewport:{width:1280,height:900},args:['--no-sandbox','--disable-blink-features=AutomationControlled']});
      ctx.on('page',addTab);ctx.pages().forEach(addTab);
      if(!tabs.size)await ctx.newPage();
      const p=tabs.get(active)||ctx.pages()[0];
      if(p)await p.goto(HOME,{waitUntil:'domcontentloaded',timeout:60000}).catch(()=>{});
      ready=true;startError=null;broadcast(JSON.stringify({t:'status',ready:true,home:HOME}));
      sendTabs();
    }catch(e){startError=e.message||String(e);console.error('Browser startup failed:',startError);broadcast(JSON.stringify({t:'status',ready:false,error:startError}));}
  })();
});
