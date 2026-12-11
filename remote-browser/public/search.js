"use strict";
function search(input,template){
 try{return new URL(input).toString()}catch{}
 try{const u=new URL("http://"+input);if(u.hostname.includes("."))return u.toString()}catch{}
 return template.replace("%s",encodeURIComponent(input));
}
