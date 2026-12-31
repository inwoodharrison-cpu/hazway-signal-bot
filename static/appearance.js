(function(){
 "use strict";const KEY="hazwayTerminalAccent",allowed=["ice","ember","emerald","blue","violet","crimson"];
 const normalize=x=>allowed.includes(x)?x:"ice";
 function get(){try{return normalize(localStorage.getItem(KEY))}catch{return "ice"}}
 function apply(v){v=normalize(v);document.documentElement.dataset.terminalAccent=v;const c=document.getElementById("terminalTheme");if(c)c.value=v;window.dispatchEvent(new CustomEvent("hazway-accent-change",{detail:v}));}
 function setup(){apply(get());const c=document.getElementById("terminalTheme");if(c)c.onchange=()=>{const v=normalize(c.value);try{localStorage.setItem(KEY,v)}catch{}apply(v)}}
 if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",setup,{once:true});else setup();
 window.addEventListener("storage",e=>{if(e.key===KEY)apply(e.newValue)});
})();
