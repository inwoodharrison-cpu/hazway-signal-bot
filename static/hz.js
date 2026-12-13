// HAZWAY shell: shared top bar (switch between DESK, OS and FLOOR) + colour theme from the live market bias.
(function(){
  const page = location.pathname.startsWith("/os") ? "os" : location.pathname.startsWith("/floor") ? "floor" : "desk";
  document.body.classList.add("hz", page);
  const bar = document.createElement("div"); bar.className = "hzbar";
  bar.innerHTML = `<a class="hzlogo" href="/"><i></i>HAZWAY</a>
    <nav class="hznav"><a href="/" class="${page==="desk"?"on":""}">DESK<small>LIVE CONTROL ROOM</small></a><a href="/os" class="${page==="os"?"on":""}">OS<small>STRATEGY ENGINE</small></a><a href="/floor" class="${page==="floor"?"on":""}">FLOOR<small>THE TEAM AT WORK</small></a></nav>
    <span class="hzsp"></span><span class="hzp b" id="hzBias">◆ NEUTRAL</span><span class="hzp" id="hzMkt">—</span><span class="hzclk" id="hzClk">—</span>`;
  document.body.prepend(bar);
  const why = document.createElement("div"); why.className = "hzwhy"; bar.after(why);
  document.getElementById("hzBias").onclick = () => why.classList.toggle("on");
  let last = null;
  const set = (b) => {
    document.body.classList.remove("bull", "bear");
    if (b.bias === "BULLISH") document.body.classList.add("bull");
    if (b.bias === "BEARISH") document.body.classList.add("bear");
    const el = document.getElementById("hzBias");
    el.textContent = b.bias === "BULLISH" ? "▲ BULLISH" : b.bias === "BEARISH" ? "▼ BEARISH" : "◆ NEUTRAL";
    el.title = "Tap to see why";
    last = b;
    const parts = (b.parts || []).map(p => `${p.name}: <b>${p.bias.toLowerCase()}</b>`).join(" · ") || "waiting for the agents' readings";
    document.querySelector(".hzwhy").innerHTML = `<b>${b.bias === "BULLISH" ? "▲ Bullish" : b.bias === "BEARISH" ? "▼ Bearish" : "◆ Neutral"}</b> — the page colour follows what the agents read.
      Green = bullish, red = bearish, gold = no clear lean.<br>${parts} (price structure counts double; the retail crowd is read the other way)`;
  };
  async function pulse(){
    try{
      const p = await (await fetch("/api/pulse")).json();
      set(p.bias || {bias:"NEUTRAL"});
      const m = document.getElementById("hzMkt"); m.className = "hzp " + (p.market.open ? "live" : "closed");
      m.textContent = p.market.open ? "● LIVE" : "MARKET CLOSED"; m.title = p.market.note || "";
    }catch(e){}
  }
  setInterval(() => { document.getElementById("hzClk").textContent = new Date().toLocaleTimeString("en-GB",{timeZone:"Europe/London"}) + " UK"; }, 1000);
  pulse(); setInterval(pulse, 10000);
  setTimeout(() => set(last || {bias:"NEUTRAL"}), 0);
  window.HZ = { setBias: set };
})();
