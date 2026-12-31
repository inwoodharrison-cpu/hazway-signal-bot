/* Direct Web Push on the installed Hazway app. No external service or fetch interception. */
(function(){
  'use strict';
  const KEY='hazwayScannerPushDevice', $=id=>document.getElementById(id);
  let owner=false,busy=false,registered=false,lastRefresh=0,generation=0;
  const getID=()=>{try{return localStorage.getItem(KEY)}catch{return null}};
  const storeID=id=>{try{id?localStorage.setItem(KEY,id):localStorage.removeItem(KEY)}catch{}};
  const tell=t=>{if($('phonePushStatus'))$('phonePushStatus').textContent=t};
  const supported=()=>Boolean(window.Notification&&navigator.serviceWorker&&window.PushManager);
  const ios=()=>/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  const standalone=()=>Boolean(navigator.standalone||matchMedia('(display-mode: standalone)').matches);
  function buttons(){const available=owner&&supported()&&(!ios()||standalone());
    $('phonePushEnable').disabled=busy||!available||registered;
    $('phonePushTest').disabled=busy||!available||!registered;
    $('phonePushDisable').disabled=busy||!owner||!getID();
  }
  async function api(path,body){const r=await fetch('/notifications/'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-Hazway-Request':'1'},credentials:'same-origin',cache:'no-store',body:body===undefined?undefined:JSON.stringify(body)});if(!r.ok)throw Error(r.status===401?'Sign in to Hazway first.':r.status===429?'A test was sent recently. Wait a few seconds.':'Request failed ('+r.status+').');return r.json()}
  const bytes=s=>Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-s.length%4)%4)),c=>c.charCodeAt(0));
  async function worker(){
    await navigator.serviceWorker.register('/hazway-sw.js',{scope:'/'});
    const reg=await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(Error('Notification worker is not ready. Reload Hazway.')),10000))]);
    if(new URL(reg.scope).pathname!=='/')throw Error('Open the main Hazway app to enable notifications.');
    return reg;
  }
  async function status(id){return api('device-status',{device:id})}
  const displayState=s=>s==='device receipt'?'Test displayed on this device.':s==='device receipt: delayed'?'Test displayed late; notification arrived after expiry.':s==='device receipt: timing unverified'?'Test displayed; older app did not report timing.':s==='push service accepted'?'Test accepted by the push service; check your iPhone notification centre.':s?'Test delivery: '+s+'.':'No test received yet.';
  async function refresh(isOwner){
    if(owner!==isOwner){owner=isOwner;generation++;registered=false;lastRefresh=0;}
    buttons();if(!owner||busy)return;
    if(ios()&&!standalone()){tell('Install Hazway from Safari using Add to Home Screen first.');return}
    if(!supported()){tell('Notifications are unavailable in this browser. Open the installed app.');return}
    if(Notification.permission==='denied'){tell('Notifications are blocked. Allow Hazway in device notification settings.');return}
    if(Date.now()-lastRefresh<30000)return;lastRefresh=Date.now();const gen=generation,id=getID();
    if(!id){registered=false;buttons();tell('Not enabled on this device. Tap Enable notifications.');return}
    try{const reg=await navigator.serviceWorker.getRegistration('/scanner'),sub=reg&&await reg.pushManager.getSubscription(),state=await status(id);if(gen!==generation)return;registered=Boolean(state.registered&&sub&&Notification.permission==='granted');tell(registered?'Enabled on this device. '+displayState(state.last_test?.state):'Subscription needs to be renewed. Tap Enable.');buttons()}
    catch(e){if(gen===generation){registered=false;tell(e.message);buttons()}}
  }
  async function run(fn){if(!owner||busy)return;busy=true;buttons();try{await fn()}catch(e){tell(e.message||'Notifications could not be configured.')}finally{busy=false;buttons()}}
  function init(){
    if(!$('pushSettings'))return;
    $('phonePushEnable').onclick=()=>run(async()=>{
      if(!supported()||(ios()&&!standalone()))throw Error('Add Hazway to your Home Screen and open it first.');
      // Request permission on the direct tap (before any network or worker waits).
      if(await Notification.requestPermission()!=='granted')throw Error('Notification permission was not granted.');
      const k=await api('key'),reg=await worker();let sub=await reg.pushManager.getSubscription();
      if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes(k.public_key)});
      const a=await api('subscribe',sub.toJSON());storeID(a.device);registered=true;lastRefresh=Date.now();tell('Enabled. Tap Send test and check your lock screen or notification centre.');
    });
    $('phonePushTest').onclick=()=>run(async()=>{
      const id=getID();if(!id||!registered)throw Error('Enable notifications first.');
      tell('Sending a test notification...');
      const r=await api('test',{device:id});const event=r.event;
      tell(displayState(r.results?.[0]));
      for(let i=0;i<8;i++){await new Promise(resolve=>setTimeout(resolve,1250));if(!owner||id!==getID())return;const state=await status(id);if(state.last_test?.event===event){tell(displayState(state.last_test.state));if(state.last_test.state==='device receipt'||state.last_test.state!=='push service accepted'&&state.last_test.state!=='sending')break}}
    });
    $('phonePushDisable').onclick=()=>run(async()=>{
      const id=getID();if(id)await api('unsubscribe',{device:id});
      const reg=await navigator.serviceWorker.getRegistration('/scanner'),sub=reg&&await reg.pushManager.getSubscription();if(sub)await sub.unsubscribe();
      storeID(null);registered=false;tell('Notifications disabled for this device.');
    });
    buttons();
  }
  window.HazwayPhonePush={refresh};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
