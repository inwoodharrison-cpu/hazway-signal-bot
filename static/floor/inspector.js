const clean=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const stamp=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})
const uk=t=>Number.isFinite(Date.parse(t))?stamp.format(new Date(t))+' UK':'No update yet'
const title=s=>s.toLowerCase().replace(/\b\w/g,c=>c.toUpperCase())
export function inspector(root,data){
  const panel=root.querySelector('#agentPanel'),body=panel.querySelector('.panelBody')
  const picker=root.querySelector('#agentPick')
  let last='',group,selected=null
  for(const [key,a] of Object.entries(data.agents)){
    if(group?.label!==a.group){
      group=document.createElement('optgroup')
      group.label=a.group;picker.append(group)
    }
    group.append(new Option(title(a.name),key))
  }
  function render(key,d){
    const changed=key!==selected
    selected=key
    panel.hidden=!key
    if(!key){picker.value='';last='';return}
    const meeting=key==='council',a=d.agents[key],c=d.council
    picker.value=meeting?'':key
    const hash=JSON.stringify([key,a||c,d.preview,d.sim,key==="listener"?d.armed:null])
    if(hash===last)return
    last=hash
    panel.querySelector('.panelHead span').textContent=(d.preview?'Demo · ':d.sim?'Simulation · ':'')+(meeting?'Council room':a.code+'  /  Agent')
    for(const b of panel.querySelectorAll('[data-action=next],[data-action=prev]'))b.hidden=meeting
    if(meeting){
      if(!c)body.innerHTML='<h3>Standing by</h3><p>The team will gather here when the scanner submits a setup to the council. No vote has been recorded yet.</p>'
      else{
        const levels=[['Stop',c.sl],['TP1',c.tp1],['TP2',c.tp2]].filter(([,v])=>v!=null)
        body.innerHTML=`<h3>${clean(c.side)} · ${clean(c.entry)}</h3><small>Last meeting · ${uk(c.t)}</small>
          <p>${clean(c.strat)} · ${clean(c.regime||'')}</p>
          <section><b>${clean(c.verdict)} · ${clean(c.support)}% WEIGHTED SUPPORT</b>
          <p>${clean(c.headline)}</p><small>Risk ${clean(c.risk_pct)}% ${levels.map(([l,v])=>' · '+l+' '+clean(v)).join('')}</small></section>
          <button data-action="gather">Replay meeting</button>
          <h4>Votes · ${c.votes?.length||0} participants</h4>${(c.votes||[]).map(v=>`<article><div><b>${clean(d.agents[v.agent]?.name||v.agent)}</b><time>${v.veto?'VETO':clean(v.dir)+' '+clean(v.conf)+'%'}</time></div>${clean(v.reason)}</article>`).join('')}`
      }
    }else{
      body.innerHTML=`<h3>${clean(title(a.name))}</h3><small>${clean(a.role.split('·').slice(1).join('·').trim()||a.group)}</small>
        <section><b style="color:${a.color}">${clean(a.status)}</b><p>${clean(a.note)}</p><small>${uk(a.last)}</small></section>
        ${a.vote?`<h4>Last council · ${uk(a.vote.at)}</h4><b>${a.vote.veto?'VETO':clean(a.vote.dir)+' · '+clean(a.vote.conf)+'%'}</b><p>${clean(a.vote.reason)}</p>`:''}
        ${key==='listener'&&d.armed.length?`<h4>Armed · ${clean(d.session)}</h4><p>${d.armed.map(clean).join(' · ')}</p>`:''}
        ${a.grades?.n?`<h4>Graded votes</h4><p>${clean(a.grades.right)} correct of ${clean(a.grades.n)} graded</p>`:''}
        <h4>Activity · newest first</h4>${a.log.map(l=>`<article><div><b>${clean(l.status)}</b><time>${uk(l.date)}</time></div>${clean(l.note)}${l.n>1?' ×'+clean(l.n):''}</article>`).join('')||'<small>No activity logged since restart.</small>'}`
    }
    if(changed)body.scrollTop=0
  }
  return render
}
