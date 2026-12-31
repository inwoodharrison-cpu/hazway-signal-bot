/* One Scanner shell, one catalogue; no duplicated trade controls or providers. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.HazwayWorkspace=api})(typeof self!=='undefined'?self:this,function(){
'use strict';
const ID=/^[a-z][a-z0-9-]{0,40}$/;
const localRoute=/^\/(?!\/)[A-Za-z0-9/_-]*(?:#[A-Za-z0-9_-]+)?$/;
const programPaths=new Set(['/gold','/command','/os','/training','/competition','/skipped','/review','/groups','/research/external','/quant','/city']);
function validate(data){
 if(!data||data.version!=='hazway-workspace-v1'||!Array.isArray(data.modules)||data.modules.length>60)return [];
 const seen=new Set(),out=[];
 for(const m of data.modules){
  if(!m||!ID.test(m.id)||seen.has(m.id)||typeof m.title!=='string'||typeof m.group!=='string'||typeof m.description!=='string'||typeof m.href!=='string'||!localRoute.test(m.href)||typeof m.native!=='boolean'||typeof m.owner!=='boolean')continue;
  if(m.native!==m.href.startsWith('/scanner#')||(!m.native&&!programPaths.has(m.href.split('#')[0])))continue;
  if(m.look!==null&&!['overview','new','old'].includes(m.look))continue;
  seen.add(m.id);out.push({...m,title:m.title.slice(0,80),group:m.group.slice(0,40),description:m.description.slice(0,120)});
 }
 return out;
}
function filterModules(rows,query){
 const terms=String(query||'').toLowerCase().trim().split(/\s+/).filter(Boolean);
 return rows.filter(m=>terms.every(t=>[m.title,m.group,m.description,m.id].join(' ').toLowerCase().includes(t)));
}
function frameURL(href,origin){
 if(typeof href!=='string'||!localRoute.test(href)||!programPaths.has(href.split('#')[0]))return null;
 const url=new URL(href,origin);if(url.origin!==origin)return null;
 url.searchParams.set('workspace','scanner');return url.pathname+url.search+url.hash;
}
function internalDestination(href,origin,rows){
 let u;try{u=new URL(href,origin)}catch{return null}
 if(u.origin!==origin||u.username||u.password)return null;
 for(const [k,v] of u.searchParams){if(!((k==='workspace'||k==='embed')&&v==='scanner'))return null;}
 let path=u.pathname.replace(/\/$/,'')||'/',hash=u.hash.slice(1);
 if(path==='/'||path==='/scanner'){
  const id=routeID(hash);
  if(id!==null){if(!id||rows.some(m=>m.id===id))return {kind:'workspace',id};return null;}
  if(['live','brain','flow','auto','results','lab','bots','markets','settings','trade-room'].includes(hash||'live'))return {kind:'native',route:hash||'live'};
  return null;
 }
 if(path==='/trade-room'&&!hash)return {kind:'native',route:'trade-room'};
 if(/^\/city-v(?:[89]|10)$/.test(path))path='/city';
 const relative=path+(hash?'#'+hash:'');
 const m=rows.find(x=>!x.native&&x.href===relative);
 return m?{kind:'workspace',id:m.id}:null;
}
function routeID(hash){const m=String(hash||'').replace(/^#/,'');return m==='workspace'?'':m.startsWith('workspace-')&&ID.test(m.slice(10))?m.slice(10):null;}
function mount(section,options){
 const q=id=>section.querySelector('#'+id),frame=q('workspaceFrame'),menu=q('workspaceMenu'),select=q('workspaceSelect'),hint=q('workspaceHint'),title=q('workspaceTitle'),full=q('workspaceFull'),ownerNotice=q('workspaceOwner'),search=q('workspaceSearch'),searchBar=q('workspaceSearchBar'),count=q('workspaceResultCount');
 let catalogue=[],loading=null,selected='',loaded='',visible=false,lastOwner=null,focused=false;
 const e=(tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el};
 const theme=[
 ":root.hazway-shell{--workspace-neon:#00f0ff}",
 ":root.hazway-shell[data-terminal-accent='ember']{--workspace-neon:#ffad71}",
 ":root.hazway-shell[data-terminal-accent='emerald']{--workspace-neon:#43e5bc}",
 ":root.hazway-shell[data-terminal-accent='blue']{--workspace-neon:#6cb4ff}",
 ":root.hazway-shell[data-terminal-accent='violet']{--workspace-neon:#c399ff}",
 ":root.hazway-shell[data-terminal-accent='crimson']{--workspace-neon:#ff8ca4}",
 "@font-face{font-family:Plex;src:url(/scanner-file/plexregular.woff2) format('woff2');font-weight:400;font-display:swap}",
 "@font-face{font-family:Plex;src:url(/scanner-file/plexmedium.woff2) format('woff2');font-weight:500;font-display:swap}",
 "@font-face{font-family:Plex;src:url(/scanner-file/plexsemibold.woff2) format('woff2');font-weight:600 900;font-display:swap}",
 ":root.hazway-shell:not([data-specialized]){color-scheme:dark;--bg:#081218;--panel:#0f1c26;--card:#0f1c26;--line:#2f4b62;--ink:#f0f5f5;--text:#f0f5f5;--mute:#bdcacc;--muted:#bdcacc;--up:#3be5b0;--green:#3be5b0;--dn:#ff708c;--red:#ff708c;--am:var(--workspace-neon);--gold:var(--workspace-neon);--pu:#b98cff}",
 ".hazway-shell:not([data-specialized]) body{font-family:Plex,system-ui,sans-serif!important;font-variant-numeric:tabular-nums}",
 ".hazway-shell:not([data-specialized]) body{background:#081218;color:#f0f5f5}",
 ".hazway-shell:not([data-specialized]) :is(.box,.card,.section,.kpi,.rules,.controls,details){border-radius:5px;box-shadow:none}",
 ".hazway-shell:not([data-specialized]) :is(button,select,input){font-family:inherit}",
 ".hazway-shell:not([data-specialized]) :is(h1,h2,h3){font-weight:600;letter-spacing:-.015em}",
 ".hazway-shell:not([data-specialized]) :is(a,button,select,input):focus-visible{outline:2px solid var(--workspace-neon);outline-offset:2px}",
 // Keep the existing OS/Gold bias hues and scene canvases. Only neutral UI surfaces are harmonized.
 ".hazway-shell body.hz{--hz-bg:#081218;--hz-pn:#0f1c26;--hz-l:#2f4b62;--hz-l2:#3a5d78;--hz-d:#bdcacc;--hz-dd:#b0c4c7;background:#081218!important;transition:none!important}",
 ".hazway-shell body.hz :is(.hzbar,.top,.hdr){background:#0f1c26!important;border-color:#2f4b62;box-shadow:none;transition:none!important}",
 ".hazway-shell body.hz :is(.hzlogo,.hznav a,.hznav a small,.hzp,.hzclk,.hzwhy){font-family:Plex,system-ui,sans-serif}",
 ".hazway-shell body.hz.os{--mono:Plex,system-ui,sans-serif}",
 ".hazway-shell body.hz.os:after{display:none}",
 ".hazway-shell body.hz :is(.pn,.pill,.btn,.hznav,.hzp){border-radius:5px;box-shadow:none}",
 ".hazway-shell body.hz .pn{background:#0f1c26!important;transition:none!important}",
 ".hazway-shell body.hz .pn:before,.hazway-shell body.hz .pn:after{display:none}",
 ".hazway-shell body.hz.os .phase .tag{box-shadow:none;text-shadow:none;border-radius:5px}",
 ".hazway-shell[data-program='training'] :is(header,.section){background:#0f1c26;border-color:#2f4b62;color:#f0f5f5}",
 ".hazway-shell[data-program='training'] :is(a,button,select){background:#0f2533;color:#f0f5f5;border:1px solid #3a5d78;border-radius:5px}",
 ".hazway-shell[data-program='training'] button.active{color:#102326;background:var(--workspace-neon);border-color:var(--workspace-neon);box-shadow:0 0 12px color-mix(in srgb,var(--workspace-neon) 55%,transparent)}",
 ".hazway-shell[data-program='training'] :is(.muted,.row span){color:#bdcacc}",
 ".hazway-shell[data-program='training'] :is(.row,td,th){border-color:#2f4b62}",
 ".hazway-shell:is([data-program='review'],[data-program='competition'],[data-program='skipped'],[data-program='research-external']) :is(a,h2,.pos){color:var(--workspace-neon)}",
 ".hazway-shell:is([data-program='review'],[data-program='competition'],[data-program='skipped']) :is(.meta,p.sub,.best){color:#bdcacc}"
 ].join("");
 function attachTheme(){
  try{const d=frame.contentDocument;if(!d||!d.documentElement||frame.contentWindow.location.origin!==location.origin)return;
   const loc=frame.contentWindow.location,pathname=loc.pathname;
   if(visible&&frame.contentWindow.location.origin===location.origin){
     const actual=internalDestination(pathname+loc.hash,location.origin,catalogue);
     if(actual?.kind==='native'){options.native(actual.route,null);return;}
     if(actual?.kind==='workspace'&&actual.id&&actual.id!==selected){selected=actual.id;loaded=actual.id;options.navigate(actual.id);}
   }
   // Specialist charts, 3D scenes and camera controls retain their own visuals.
   const special=/^\/(quant|gold|city(?:-v\d+)?|command|dappa)(?:\/|$)/.test(pathname);
   d.documentElement.classList.add('hazway-shell');d.documentElement.dataset.terminalAccent=document.documentElement.dataset.terminalAccent||'ice';d.documentElement.dataset.program=pathname.replace(/^\//,'').replaceAll('/','-');if(special)d.documentElement.dataset.specialized='1';
   if(!d.getElementById('hazway-shell-design')){const s=d.createElement('style');s.id='hazway-shell-design';s.textContent=theme;d.head?.appendChild(s)}
   // Known internal app destinations stay inside the workspace; no nested scanner.
   d.addEventListener('click',evt=>{
     if(evt.defaultPrevented||evt.button!==0||evt.ctrlKey||evt.metaKey||evt.shiftKey||evt.altKey)return;
     const a=evt.target?.closest?.('a[href]');if(!a||a.hasAttribute('download'))return;
     let target;try{target=new URL(a.href,location.origin)}catch{return}
     if(target.origin!==location.origin)return;
     if(target.pathname==='/broker-access'){evt.preventDefault();location.href='/broker-access?next=scanner';return}
     const dest=internalDestination(target.href,location.origin,catalogue);
     if(dest){evt.preventDefault();if(dest.kind==='native')options.native(dest.route,null);else if(dest.id!==selected)options.navigate(dest.id);return;}
     // A known module with a meaningful query stays in the current frame,
     // never discard filters or open a second window. Downloads remain native.
     if(programPaths.has(target.pathname.replace(/\/$/,''))&&['_blank','_top'].includes(a.target)){a.target='_self';}

   });
  }catch{/* No cross-origin DOM access. */}
 }
 frame.addEventListener('load',attachTheme);
 addEventListener('hazway-accent-change',e=>{try{if(frame.contentWindow.location.origin===location.origin)frame.contentDocument.documentElement.dataset.terminalAccent=e.detail}catch{}});
 function drawMenu(){
  menu.replaceChildren();select.replaceChildren(e('option','Choose a program'));select.firstChild.value='';
  const rows=filterModules(catalogue,search.value);count.textContent=rows.length+' of '+catalogue.length+' programs';
  if(!rows.length)menu.append(e('p','No matching program. Try a different search.','empty'));
  for(const group of [...new Set(rows.map(m=>m.group))]){
   const heading=e('h3',group),grid=e('div',null,'ws-grid');menu.append(heading,grid);
   for(const m of rows.filter(m=>m.group===group)){
    const a=e('a',null,'ws-card');a.href=m.native?(m.id==='brain'||m.id==='flow'?'/scanner#'+m.id:m.href):'/scanner#workspace-'+m.id;
    a.append(e('b',m.title),e('small',m.description));a.addEventListener('click',ev=>{if(ev.button!==0||ev.ctrlKey||ev.metaKey)return;ev.preventDefault();if(m.native)options.native(m.href.split('#')[1],m.look);else options.navigate(m.id);});grid.append(a);
   }
  }
  for(const m of catalogue){const opt=e('option',m.group+' · '+m.title);opt.value=m.id;select.append(opt);}
  select.value=selected;
 }
 function ensure(){
  if(catalogue.length)return Promise.resolve(catalogue);
  if(loading)return loading;
  hint.textContent='Loading the existing programs…';
  loading=fetch('/api/workspace/modules',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(raw=>{
   const rows=validate(raw);if(!rows.length)throw Error();catalogue=rows;drawMenu();return catalogue;
  }).catch(()=>{hint.textContent='Workspace catalogue unavailable. Existing scanner tabs remain usable.';return []}).finally(()=>{loading=null});
  return loading;
 }
 function navigateFrame(url){try{frame.contentWindow.location.replace(url)}catch{frame.src=url}}
 function stop(){frame.hidden=true;ownerNotice.hidden=true;if(loaded){loaded='';navigateFrame('about:blank');}}
 function measure(){
  if(!visible||frame.hidden)return;
  const mobile=matchMedia('(max-width:900px),(pointer:coarse) and (orientation:landscape) and (max-height:480px)').matches,bottom=mobile?(document.querySelector('nav.tabs')?.getBoundingClientRect().height||60):12;
  const viewport=window.visualViewport,top=Math.max(0,frame.getBoundingClientRect().top-(viewport?.offsetTop||0));
  frame.style.height=Math.max(mobile?160:360,Math.floor((viewport?.height||innerHeight)-top-bottom-6))+'px';

 }
 function update(){
  if(!visible)return;
  const m=catalogue.find(x=>x.id===selected);select.value=m?.id||'';
  if(!m){setFocus(false);stop();searchBar.hidden=false;title.textContent='Workspace';hint.textContent=catalogue.length?'All your existing Hazway tools in one place.':'Loading the existing programs…';full.hidden=true;menu.hidden=false;return;}
  if(m.native){options.native(m.href.split('#')[1],m.look);return;}
  searchBar.hidden=true;title.textContent=m.title;hint.textContent=m.description;full.hidden=false;menu.hidden=true;
  if(m.owner&&!options.owner()){
   setFocus(false);full.hidden=true;stop();ownerNotice.hidden=false;return;
  }
  ownerNotice.hidden=true;
  if(options.replay()){setFocus(false);full.hidden=true;stop();hint.textContent='Exit replay to use this live workspace tool.';return;}
  const url=frameURL(m.href,location.origin);if(!url){stop();hint.textContent='Program unavailable.';return;}
  frame.hidden=false;
  if(loaded!==m.id){loaded=m.id;navigateFrame(url);}
  measure();
 }
 function show(id){
  visible=true;if(selected!==(id||''))setFocus(false);selected=id||'';const token=selected;
  section.hidden=false;ensure().then(()=>{if(visible&&selected===token)update()});
 }
 function hide(){visible=false;setFocus(false);section.hidden=true;stop();}
 function refresh(){if(visible&&catalogue.length){const owner=options.owner();if(lastOwner!==owner||options.replay()){lastOwner=owner;update();}}}
 function setFocus(on){
  focused=!!on;section.classList.toggle('workspace-focused',focused);
  full.setAttribute('aria-pressed',String(focused));full.textContent=focused?'Exit focus':'Focus';
  measure();
 }
 full.addEventListener('click',()=>{if(visible&&!frame.hidden)setFocus(!focused)});
 addEventListener('keydown',e=>{if(e.key==='Escape'&&focused)setFocus(false)});
 select.addEventListener('change',()=>options.navigate(select.value));
 q('workspaceAll').addEventListener('click',()=>{search.value='';drawMenu();options.navigate('')});
 search.addEventListener('input',drawMenu);
 addEventListener('resize',measure);window.visualViewport?.addEventListener('resize',measure);
 return {show,hide,refresh,measure};
}
return {validate,filterModules,frameURL,routeID,internalDestination,mount};
});
