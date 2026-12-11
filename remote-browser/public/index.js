"use strict";
const form=document.getElementById("proxy-form");
const address=document.getElementById("address");
const view=document.getElementById("view");
const statusEl=document.getElementById("status");
const {ScramjetController}=$scramjetLoadController();
const scramjet=new ScramjetController({files:{wasm:"/scram/scramjet.wasm.wasm",all:"/scram/scramjet.all.js",sync:"/scram/scramjet.sync.js"}});
const scramjetReady=scramjet.init();
const connection=new BareMux.BareMuxConnection("/baremux/worker.js");
let frame=null,home="https://sprixportal.jp/",starting=null;
function setStatus(t){statusEl.textContent=t}
async function startProxy(url){
 if(starting) return starting;
 starting=(async()=>{
  setStatus("تهيئة البروكسي...");
  try{
   await registerSW();
   await scramjetReady;
   const wispUrl=(location.protocol==="https:"?"wss":"ws")+"://"+location.host+"/wisp/";
   if((await connection.getTransport())!=="/libcurl/index.mjs"){
    await connection.setTransport("/libcurl/index.mjs",[{websocket:wispUrl}]);
   }
   await navigator.serviceWorker.ready;
   if(!frame){
    frame=scramjet.createFrame();
    frame.frame.id="proxy-frame";
    view.appendChild(frame.frame);
   }
   document.getElementById("welcome").classList.add("hidden");
   const target=search(url,"https://www.google.com/search?q=%s");
   address.value=target;
   frame.go(target);
   setStatus("البروكسي جاهز");
  }catch(err){
   setStatus("فشل تشغيل البروكسي");
   console.error("Scramjet startup failed:",err);
   alert("تعذر تشغيل البروكسي: "+(err?.message||err));
  }finally{
   starting=null;
  }
 })();
 return starting;
}
form.addEventListener("submit",e=>{e.preventDefault();startProxy(address.value)});
document.getElementById("back").addEventListener("click",()=>frame?.back());
document.getElementById("forward").addEventListener("click",()=>frame?.forward());
document.getElementById("reload").addEventListener("click",()=>frame?.reload());
document.querySelectorAll("[data-url]").forEach(b=>b.addEventListener("click",()=>startProxy(b.dataset.url)));
(async()=>{
 try{const r=await fetch("/api/status",{cache:"no-store"});if(r.ok){const j=await r.json();if(j.home)home=j.home}}catch{}
 address.value=home;
 startProxy(home);
})();
