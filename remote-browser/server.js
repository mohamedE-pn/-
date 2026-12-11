const express=require('express'),http=require('http'),{WebSocketServer}=require('ws'),{chromium}=require('playwright');
const KEY=process.env.ACCESS_KEY||'';
const HOME=process.env.HOME_URL||'https://sprix-portal.com/';
const KEYS=(process.env.GEMINI_API_KEYS||'').split(',').map(s=>s.trim()).filter(Boolean);
let ki=0,ctx,active=null,cdp=null,nextId=1;const tabs=new Map();
const app=express();
const allowedOrigins=(process.env.ALLOWED_ORIGINS||'').split(',').map(s=>s.trim()).filter(Boolean);
app.use((req,res,next)=>{const origin=req.headers.origin;if(origin&&allowedOrigins.includes(origin))res.setHeader('Access-Control-Allow-Origin',origin);res.setHeader('Vary','Origin');res.setHeader('Access-Control-Allow-Headers','Content-Type,X-Key');res.setHeader('Access-Control-Allow-Methods','GET,POST,OPTIONS');if(req.method==='OPTIONS')return res.sendStatus(204);next()});
app.use(express.json());app.use(express.static('public'));
app.get('/health',(req,res)=>res.json({ok:true}));
const server=http.createServer(app);
const wss=new WebSocketServer({noServer:true});
server.on('upgrade',(req,sock,head)=>{
  const k=new URL(req.url,'http://x').searchParams.get('k')||'';
  if(KEY&&k!==KEY){sock.destroy();return}
  wss.handleUpgrade(req,sock,head,ws=>wss.emit('connection',ws));
});
const broadcast=d=>wss.clients.forEach(c=>c.readyState===1&&c.send(d));
const fixUrl=u=>/^https?:\/\//i.test(u)?u:(/^[^\\s]+\\.[^\\s]+$/.test(u)?'https://'+u:'https://www.google.com/search?q='+encodeURIComponent(u));
async function sendTabs(){
  const list=[];
  for(const [id,p] of tabs){let t='';try{t=await p.title()}catch{}list.push({id,title:t||p.url(),url:p.url()})}
  broadcast(JSON.stringify({t:'tabs',tabs:list,active}));
}
async function activate(id){
  if(cdp){try{await cdp.send('Page.stopScreencast');await cdp.detach()}catch{}cdp=null}
  active=id;const p=tabs.get(id);if(!p)return;
  await p.bringToFront().catch(()=>{});
  const s=await ctx.newCDPSession(p);cdp=s;
  s.on('Page.screencastFrame',f=>{broadcast(Buffer.from(f.data,'base64'));s.send('Page.screencastFrameAck',{sessionId:f.sessionId}).catch(()=>{})});
  await s.send('Page.startScreencast',{format:'jpeg',quality:60,maxWidth:1280,maxHeight:720});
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
  activate(id);
}
wss.on('connection',ws=>{
  sendTabs();if(active)activate(active);
  ws.on('message',async raw=>{
    let m;try{m=JSON.parse(raw)}catch{return}
    const p=tabs.get(active);
    try{switch(m.t){
      case 'new':{const np=await ctx.newPage();await np.goto(m.url?fixUrl(m.url):HOME).catch(()=>{});break}
      case 'switch':await activate(m.id);break;
      case 'close':await tabs.get(m.id)?.close();break;
      case 'go':await p.goto(fixUrl(m.url)).catch(()=>{});break;
      case 'back':await p.goBack().catch(()=>{});break;
      case 'fwd':await p.goForward().catch(()=>{});break;
      case 'reload':await p.reload().catch(()=>{});break;
      case 'click':await p.mouse.click(m.x,m.y);break;
      case 'wheel':await p.mouse.wheel(0,m.dy);break;
      case 'text':await p.keyboard.insertText(m.s);break;
      case 'key':await p.keyboard.press(m.k);break;
    }}catch(e){}
  });
});
app.post('/api/gemini',async(req,res)=>{
  if(KEY&&req.get('x-key')!==KEY)return res.status(401).end();
  if(!KEYS.length)return res.json({error:'ضيف GEMINI_API_KEYS في المتغيرات'});
  const p=tabs.get(active);let page='';
  try{page=await p.evaluate(()=>document.body.innerText.slice(0,12000))}catch{}
  const prompt=`إنت مساعد داخل متصفح. الصفحة المفتوحة: ${p?p.url():''}\nمحتواها:\n${page}\n\nسؤال المستخدم: ${req.body.q}\nجاوب بالعربي بشكل مختصر.`;
  for(let i=0;i<KEYS.length;i++){
    const k=KEYS[ki++%KEYS.length];
    try{
      const r=await fetch(`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${k}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({contents:[{parts:[{text:prompt}]}]})});
      const j=await r.json();
      const t=j.candidates?.[0]?.content?.parts?.map(x=>x.text).join('');
      if(t)return res.json({text:t});
    }catch{}
  }
  res.json({error:'كل مفاتيح جيميناي فشلت'});
});
(async()=>{
  ctx=await chromium.launchPersistentContext(process.env.PROFILE_DIR||'/config/profile',{headless:true,viewport:{width:1280,height:720},args:['--no-sandbox','--disable-blink-features=AutomationControlled']});
  ctx.on('page',addTab);ctx.pages().forEach(addTab);
  if(!tabs.size)await ctx.newPage();
  const p=tabs.get(active)||ctx.pages()[0];
  await p.goto(HOME).catch(()=>{});
  server.listen(process.env.PORT||3000,'0.0.0.0');
})();
