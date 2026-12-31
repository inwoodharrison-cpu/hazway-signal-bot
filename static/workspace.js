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
function routeID(hash){const m=String(hash||'').replace(/^#/,'');return m==='workspace'?'':m.startsWith('workspace-')&&ID.test(m.slice(10))?m.slice(10):null;}
function mount(section,options){
 const q=id=>section.querySelector('#'+id),frame=q('workspaceFrame'),menu=q('workspaceMenu'),select=q('workspaceSelect'),hint=q('workspaceHint'),title=q('workspaceTitle'),full=q('workspaceFull'),ownerNotice=q('workspaceOwner'),search=q('workspaceSearch'),searchBar=q('workspaceSearchBar'),count=q('workspaceResultCount');
 let catalogue=[],loading=null,selected='',loaded='',visible=false,lastOwner=null;
 const e=(tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el};
 const theme=[
 "@font-face{font-family:Plex;src:url(/scanner-file/plexregular.woff2) format('woff2');font-weight:400;font-display:swap}",
 "@font-face{font-family:Plex;src:url(/scanner-file/plexmedium.woff2) format('woff2');font-weight:500;font-display:swap}",
 "@font-face{font-family:Plex;src:url(/scanner-file/plexsemibold.woff2) format('woff2');font-weight:600 900;font-display:swap}",
 ":root.hazway-shell:not([data-specialized]){color-scheme:dark;--bg:#171916;--panel:#20231f;--card:#20231f;--line:#383d34;--ink:#e4e0d5;--text:#e4e0d5;--mute:#a7ab9e;--muted:#a7ab9e;--up:#88b39c;--green:#88b39c;--dn:#dd8d81;--red:#dd8d81;--am:#c6a277;--gold:#c6a277;--pu:#b98cff}",
 ".hazway-shell:not([data-specialized]) body{font-family:Plex,system-ui,sans-serif!important;font-variant-numeric:tabular-nums}",
 ".hazway-shell:not([data-specialized]) body{background:#171916;color:#e4e0d5}",
 ".hazway-shell:not([data-specialized]) :is(.box,.card,.section,.kpi,.rules,.controls,details){border-radius:5px;box-shadow:none}",
 ".hazway-shell:not([data-specialized]) :is(button,select,input){font-family:inherit}",
 ".hazway-shell:not([data-specialized]) :is(h1,h2,h3){font-weight:600;letter-spacing:-.015em}",
 ".hazway-shell:not([data-specialized]) :is(a,button,select,input):focus-visible{outline:2px solid #c6a277;outline-offset:2px}",
 // Keep the existing OS/Gold bias hues and scene canvases. Only neutral UI surfaces are harmonized.
 ".hazway-shell body.hz{--hz-bg:#171916;--hz-pn:#20231f;--hz-l:#383d34;--hz-l2:#43483d;--hz-d:#a7ab9e;--hz-dd:#8b9384;background:#171916!important;transition:none!important}",
 ".hazway-shell body.hz :is(.hzbar,.top,.hdr){background:#20231f!important;border-color:#383d34;box-shadow:none;transition:none!important}",
 ".hazway-shell body.hz :is(.hzlogo,.hznav a,.hznav a small,.hzp,.hzclk,.hzwhy){font-family:Plex,system-ui,sans-serif}",
 ".hazway-shell body.hz.os{--mono:Plex,system-ui,sans-serif}",
 ".hazway-shell body.hz.os:after{display:none}",
 ".hazway-shell body.hz :is(.pn,.pill,.btn,.hznav,.hzp){border-radius:5px;box-shadow:none}",
 ".hazway-shell body.hz .pn{background:#20231f!important;transition:none!important}",
 ".hazway-shell body.hz .pn:before,.hazway-shell body.hz .pn:after{display:none}",
 ".hazway-shell body.hz.os .phase .tag{box-shadow:none;text-shadow:none;border-radius:5px}",
 ".hazway-shell[data-program='training'] :is(header,.section){background:#20231f;border-color:#383d34;color:#e4e0d5}",
 ".hazway-shell[data-program='training'] :is(a,button,select){background:#292c26;color:#e4e0d5;border:1px solid #43483d;border-radius:5px}",
 ".hazway-shell[data-program='training'] button.active{color:#171916;background:#c6a277;border-color:#c6a277}",
 ".hazway-shell[data-program='training'] :is(.muted,.row span){color:#a7ab9e}",
 ".hazway-shell[data-program='training'] :is(.row,td,th){border-color:#383d34}",
 ".hazway-shell:is([data-program='review'],[data-program='competition'],[data-program='skipped'],[data-program='research-external']) :is(a,h2,.pos){color:#c6a277}",
 ".hazway-shell:is([data-program='review'],[data-program='competition'],[data-program='skipped']) :is(.meta,p.sub,.best){color:#a7ab9e}"
 ].join("");
 function attachTheme(){
  try{const d=frame.contentDocument;if(!d||!d.documentElement||frame.contentWindow.location.origin!==location.origin)return;
   const pathname=frame.contentWindow.location.pathname;
   // Specialist charts, 3D scenes and camera controls retain their own visuals.
   const special=/^\/(quant|gold|city(?:-v\d+)?|command|dappa)(?:\/|$)/.test(pathname);
   d.documentElement.classList.add('hazway-shell');d.documentElement.dataset.program=pathname.replace(/^\//,'').replaceAll('/','-');if(special)d.documentElement.dataset.specialized='1';
   if(!d.getElementById('hazway-shell-design')){const s=d.createElement('style');s.id='hazway-shell-design';s.textContent=theme;d.head?.appendChild(s)}
   // Known internal app destinations stay inside the workspace; no nested scanner.
   d.addEventListener('click',evt=>{
     if(evt.defaultPrevented||evt.button!==0||evt.ctrlKey||evt.metaKey||evt.shiftKey||evt.altKey)return;
     const a=evt.target?.closest?.('a[href]');if(!a||a.hasAttribute('download')||a.target==='_blank')return;
     let target;try{target=new URL(a.href,location.origin)}catch{return}
     if(target.origin!==location.origin)return;
     const relative=target.pathname+target.hash;
     if(target.pathname==='/broker-access'){evt.preventDefault();location.href='/broker-access?next=scanner';return}
     if(target.pathname==='/'||target.pathname==='/scanner'||target.pathname==='/scanner/'){
       evt.preventDefault();options.native(target.hash.replace(/^#/,'')||'live',null);return;
     }
     const m=catalogue.find(x=>!x.native&&x.href===relative);
     if(m){evt.preventDefault();if(m.id!==selected)options.navigate(m.id);}
   });
  }catch{/* No cross-origin DOM access. */}
 }
 frame.addEventListener('load',attachTheme);
 function drawMenu(){
  menu.replaceChildren();select.replaceChildren(e('option','Choose a program'));select.firstChild.value='';
  const rows=filterModules(catalogue,search.value);count.textContent=rows.length+' of '+catalogue.length+' programs';
  if(!rows.length)menu.append(e('p','No matching program. Try a different search.','empty'));
  for(const group of [...new Set(rows.map(m=>m.group))]){
   const heading=e('h3',group),grid=e('div',null,'ws-grid');menu.append(heading,grid);
   for(const m of rows.filter(m=>m.group===group)){
    const a=e('a',null,'ws-card');a.href=m.native?m.href:'/scanner#workspace-'+m.id;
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
  full.target=matchMedia('(max-width:900px),(pointer:coarse) and (orientation:landscape) and (max-height:480px)').matches?'_self':'_blank';
 }
 function update(){
  if(!visible)return;
  const m=catalogue.find(x=>x.id===selected);select.value=m?.id||'';
  if(!m){stop();searchBar.hidden=false;title.textContent='Workspace';hint.textContent=catalogue.length?'All your existing Hazway tools in one place.':'Loading the existing programs…';full.hidden=true;menu.hidden=false;return;}
  if(m.native){options.native(m.href.split('#')[1],m.look);return;}
  searchBar.hidden=true;title.textContent=m.title;hint.textContent=m.description;full.href=m.href;full.target=matchMedia('(max-width:900px),(pointer:coarse) and (orientation:landscape) and (max-height:480px)').matches?'_self':'_blank';full.hidden=false;menu.hidden=true;
  if(m.owner&&!options.owner()){
   stop();ownerNotice.hidden=false;return;
  }
  ownerNotice.hidden=true;
  if(options.replay()){stop();hint.textContent='This module uses real data; exit replay or open its direct page.';return;}
  const url=frameURL(m.href,location.origin);if(!url){stop();hint.textContent='Program unavailable.';return;}
  frame.hidden=false;
  if(loaded!==m.id){loaded=m.id;navigateFrame(url);}
  measure();
 }
 function show(id){
  visible=true;selected=id||'';const token=selected;
  section.hidden=false;ensure().then(()=>{if(visible&&selected===token)update()});
 }
 function hide(){visible=false;section.hidden=true;stop();}
 function refresh(){if(visible&&catalogue.length){const owner=options.owner();if(lastOwner!==owner||options.replay()){lastOwner=owner;update();}}}
 select.addEventListener('change',()=>options.navigate(select.value));
 q('workspaceAll').addEventListener('click',()=>{search.value='';drawMenu();options.navigate('')});
 search.addEventListener('input',drawMenu);
 addEventListener('resize',measure);window.visualViewport?.addEventListener('resize',measure);
 return {show,hide,refresh,measure};
}
return {validate,filterModules,frameURL,routeID,mount};
});
