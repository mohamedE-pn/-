"use strict";
const stockSW="/sw.js";
async function registerSW(){
 if(!("serviceWorker" in navigator)) throw new Error("المتصفح لا يدعم Service Worker");
 if(location.protocol!=="https:"&&location.hostname!=="localhost") throw new Error("يلزم اتصال HTTPS لتشغيل البروكسي");
 await navigator.serviceWorker.register(stockSW,{scope:"/"});
}
