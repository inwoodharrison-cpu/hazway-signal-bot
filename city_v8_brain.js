// The city's brain: a giant neural centrepiece wired into every department.
// Signal packets come from the city's existing verified-transfer flow; this file
// only supplies the geometry, the cables and the glow.
const H = 41, RX = 13.5, RY = 10.5, RZ = 16;

function surfacePoint(T, n) {
  const x = n.x, y = n.y, z = n.z;
  const w = Math.sin(y * 7 + 2.2 * Math.sin(z * 5)) + Math.sin(z * 8 + 2.4 * Math.sin(x * 6 + y * 3)) + Math.sin(x * 9 + 2 * Math.sin(y * 6 + z * 4));
  const fold = 1 - Math.abs(Math.sin(w * 1.75));            // 1 in a groove, 0 on a ridge
  const fissure = Math.exp(-x * x * 160) * Math.max(0, y + .35);
  const s = 1 + .085 * (1 - fold * fold) - .05 - .16 * fissure;
  const yy = y < -.35 ? -.35 + (y + .35) * .5 : y;          // flattened underside
  return { p: new T.Vector3(x * RX * s, yy * RY * s, z * RZ * s), groove: Math.max(fold ** 3, fissure) };
}

export function buildBrain(T, { scene, departments, palette, accents, box, materials, slots, obstacles }) {
  const root = new T.Group();
  root.name = 'Hazway brain';
  scene.add(root);
  const time = { value: 0 }, flash = { value: 0 }, flashColor = { value: new T.Color(0x8ff3ff) };

  const geo = new T.SphereGeometry(1, 224, 144);
  const pos = geo.getAttribute('position'), groove = new Float32Array(pos.count), v = new T.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i).normalize();
    const s = surfacePoint(T, v);
    pos.setXYZ(i, s.p.x, s.p.y, s.p.z);
    groove[i] = s.groove;
  }
  geo.setAttribute('groove', new T.BufferAttribute(groove, 1));
  geo.computeVertexNormals();
  const skin = new T.ShaderMaterial({
    uniforms: { time, flash, flashColor },
    vertexShader: `attribute float groove;varying float vG;varying vec3 vN,vV,vP;
      void main(){vG=groove;vP=position;vN=normalize(normalMatrix*normal);
      vec4 m=modelViewMatrix*vec4(position,1.);vV=-m.xyz;gl_Position=projectionMatrix*m;}`,
    fragmentShader: `uniform float time,flash;uniform vec3 flashColor;varying float vG;varying vec3 vN,vV,vP;
      void main(){vec3 n=normalize(vN);float rim=pow(1.-abs(dot(n,normalize(vV))),2.2);
      float light=.35+.65*max(dot(n,normalize(vec3(.4,.8,.5))),0.);
      float a=pow(.5+.5*sin(vP.z*.42-time*2.1+2.*sin(vP.y*.33+time*.4)),5.);
      float b=pow(.5+.5*sin(vP.x*.51+vP.y*.37+time*1.55),7.);
      vec3 cyan=vec3(.12,.85,1.),violet=vec3(.66,.25,1.);
      vec3 vein=mix(cyan,violet,.5+.5*sin(vP.z*.16+time*.33));
      vec3 c=mix(vec3(.035,.045,.16),vec3(.16,.12,.42),light)*(1.-.55*vG);
      c+=vein*vG*(.55+2.4*max(a,b));
      c+=vein*rim*1.15;
      c+=flashColor*flash*(.25+1.8*vG+rim);
      gl_FragColor=vec4(c,1.);
      #include <colorspace_fragment>
      }`,
  });
  const brain = new T.Mesh(geo, skin);
  brain.position.y = H;
  root.add(brain);

  const additive = (color, opacity) => new T.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, blending: T.AdditiveBlending, side: T.DoubleSide, toneMapped: false });
  const aura = new T.Mesh(new T.SphereGeometry(1, 48, 32), new T.ShaderMaterial({
    uniforms: { flash }, transparent: true, depthWrite: false, blending: T.AdditiveBlending, side: T.BackSide,
    vertexShader: `varying vec3 vN,vV;void main(){vN=normalize(normalMatrix*normal);
      vec4 m=modelViewMatrix*vec4(position,1.);vV=-m.xyz;gl_Position=projectionMatrix*m;}`,
    fragmentShader: `uniform float flash;varying vec3 vN,vV;void main(){
      float g=pow(abs(dot(normalize(vN),normalize(vV))),2.6);
      gl_FragColor=vec4(vec3(.28,.42,1.)*g*(.55+.8*flash),g);}`,
  }));
  aura.scale.set(RX * 1.5, RY * 1.55, RZ * 1.45);
  aura.position.y = H;
  root.add(aura);

  // Brain stem: a column of light down into the command core.
  const stem = new T.Mesh(new T.CylinderGeometry(3.2, 4.4, H - 8, 40, 1, true), additive(0x49bfff, .16));
  stem.position.y = (H - 8) / 2 + 2;
  const spine = new T.Mesh(new T.CylinderGeometry(.9, 1.5, H - 7, 20, 1, true), additive(0xb9efff, .5));
  spine.position.y = stem.position.y;
  root.add(stem, spine);
  const rings = [0, 1, 2].map(i => {
    const r = new T.Mesh(new T.TorusGeometry(20 + i * 2.6, .13, 6, 128), additive([0x4fe8ff, 0xa45cff, 0xf1c977][i], .75));
    r.position.y = H;
    r.rotation.set(Math.PI / 2 + [-.32, .42, .08][i], [.12, -.2, .38][i], 0);
    root.add(r);
    return r;
  });

  // Synapse sparks drifting round the cortex.
  const N = 260, sp = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) {
    const a = i * 2.39996, y = 1 - 2 * (i + .5) / N, q = Math.sqrt(1 - y * y), k = 1.13 + (i % 7) * .035;
    sp.set([Math.cos(a) * q * RX * k, y * RY * k, Math.sin(a) * q * RZ * k], i * 3);
  }
  const sparkGeo = new T.BufferGeometry();
  sparkGeo.setAttribute('position', new T.BufferAttribute(sp, 3));
  const sparks = new T.Points(sparkGeo, new T.PointsMaterial({ color: 0xbdf4ff, size: .55, transparent: true, opacity: .85, depthWrite: false, blending: T.AdditiveBlending }));
  sparks.position.y = H;
  root.add(sparks);

  // One cable per building, roof to cortex, with a slow pulse travelling inward.
  const roofs = [23, 18.5, 17.5, 13.5, 18.2, 15.2, 17, 22, 26.2];
  const cables = departments.map((d, i) => {
    d.g.updateWorldMatrix(true, false);
    const from = d.g.localToWorld(new T.Vector3(0, roofs[i], i === 0 ? 0 : -1));
    const out = new T.Vector3(from.x, 0, from.z).normalize();
    const to = new T.Vector3(out.x * RX * .72, H - RY * .43, out.z * RZ * .72);
    const c1 = from.clone().lerp(to, .25); c1.y = from.y + 11;
    const c2 = from.clone().lerp(to, .78); c2.y = to.y - 7;
    const curve = new T.CubicBezierCurve3(from, c1, c2, to);
    const power = { value: 0 }, color = { value: new T.Color(palette[i]) };
    const shell = new T.Mesh(new T.TubeGeometry(curve, 64, .42, 8, false), new T.ShaderMaterial({
      uniforms: { time, power, color, offset: { value: i * .137 } },
      vertexShader: `varying vec2 vUv;void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
      fragmentShader: `uniform float time,power,offset;uniform vec3 color;varying vec2 vUv;
        void main(){float p=pow(.5+.5*sin((vUv.x*3.-time*.42+offset)*6.2831),10.);
        float edge=.55+.45*sin(vUv.y*6.2831);
        vec3 c=vec3(.035,.05,.1)*edge+color*(.38+1.5*p+1.6*power);
        gl_FragColor=vec4(c,1.);
        #include <colorspace_fragment>
        }`,
    }));
    const glow = new T.Mesh(new T.TubeGeometry(curve, 48, 1.15, 8, false), additive(palette[i], .09));
    const plug = new T.Mesh(new T.SphereGeometry(1.15, 20, 14), accents[i]);
    plug.position.copy(from);
    root.add(shell, glow, plug);
    return { curve, power, glow };
  });

  // Route for a signal: up the sender's cable, through the brain, down the receiver's.
  function route(a, b) {
    const path = new T.CurvePath();
    const up = cables[a].curve, down = cables[b].curve, mid = new T.Vector3(0, H, 0);
    path.add(up);
    path.add(new T.QuadraticBezierCurve3(up.v3.clone(), mid, down.v3.clone()));
    path.add(new T.CubicBezierCurve3(down.v3.clone(), down.v2.clone(), down.v1.clone(), down.v0.clone()));
    return path;
  }

  // Signal orbs: big enough to read from the overview.
  const orbs = Array.from({ length: 16 }, () => {
    const g = new T.Group();
    const core = new T.Mesh(new T.SphereGeometry(.95, 16, 12), new T.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }));
    const halo = new T.Mesh(new T.SphereGeometry(2.5, 16, 12), additive(0xffffff, .35));
    g.add(core, halo); g.visible = false; root.add(g);
    return { g, halo };
  });

  // The avenue up to the brain.
  const stone = new T.MeshStandardMaterial({ color: 0xcdbf9f, roughness: .55, metalness: .08 });
  const gold = new T.MeshStandardMaterial({ color: 0xc9a35a, roughness: .25, metalness: .9 });
  const water = new T.MeshStandardMaterial({ color: 0x0f5563, roughness: .06, metalness: .85, envMapIntensity: 1.8 });
  const leaf = new T.MeshStandardMaterial({ color: 0x2f6b39, roughness: .8, side: T.DoubleSide });
  const bark = new T.MeshStandardMaterial({ color: 0x6b5238, roughness: .95 });
  const lamp = new T.MeshBasicMaterial({ color: 0xffd795, toneMapped: false });
  const ave = new T.Group(); root.add(ave);
  box(ave, 13, .12, 39, 0, .09, 32, stone);
  for (const side of [-1, 1]) {
    box(ave, .22, .14, 39, side * 6.4, .13, 32, lamp);
    box(ave, 5.4, .22, 32, side * 10.2, .11, 31, gold);
    box(ave, 4.9, .26, 31.5, side * 10.2, .13, 31, water);
    for (let z = 19; z <= 44; z += 6.25) {
      const jet = new T.Mesh(new T.CylinderGeometry(.09, .28, 3.4, 8, 1, true), additive(0xcdefff, .5));
      jet.position.set(side * 10.2, 1.9, z); ave.add(jet);
    }
    for (let z = 17; z <= 47; z += 7.5) {
      const x = side * 14.4, trunk = new T.Mesh(new T.CylinderGeometry(.18, .3, 7, 8), bark);
      trunk.position.set(x, 3.5, z); ave.add(trunk);
      for (let k = 0; k < 9; k++) {
        const frond = new T.Mesh(new T.ConeGeometry(.55, 3.9, 4), leaf);
        frond.scale.z = .16;
        frond.position.set(x, 7, z);
        frond.rotation.order = 'YXZ';
        frond.rotation.set(1.95 + (k % 3) * .12, k * Math.PI * 2 / 9, 0);
        frond.translateY(1.85); ave.add(frond);
      }
      obstacles.push({ x, z, r: .5, h: 7 });
    }
    box(ave, 1.8, 25, 1.8, side * 9.2, 12.5, 50.5, gold);
    box(ave, .2, 22, .2, side * 8.2, 12, 51.45, lamp);
    obstacles.push({ x: side * 9.2, z: 50.5, r: 1.25, h: 25 });
  }
  box(ave, 20.2, 1.5, 2, 0, 25.3, 50.5, gold);
  box(ave, 18.5, .18, .18, 0, 24.35, 51.45, lamp);

  // Everything the desk does: scans, news checks, agent-to-agent messages.
  // Each new piece of recorded activity sends a spark up that building's cable and a line to the feed.
  const feed = document.createElement('div');
  feed.id = 'hz-brain-feed';
  feed.hidden = true;
  feed.innerHTML = '<b>BRAIN · LIVE</b><div></div><a href="/competition">The league &rsaquo;</a><a href="/skipped">Took vs skipped &rsaquo;</a><a href="/review">Review &rsaquo;</a>';
  const style = document.createElement('style');
  style.textContent = `#hz-brain-feed{position:fixed;z-index:11;left:16px;bottom:96px;width:min(340px,calc(100vw - 32px));padding:0;color:#fff;text-shadow:0 1px 3px #000,0 0 10px #000c;font:12px/1.35 system-ui;pointer-events:none}
#hz-brain-feed[hidden]{display:none}#hz-brain-feed b{font-size:10px;letter-spacing:.14em;color:#6fe6ff}
#hz-brain-feed p{margin:6px 0 0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}#hz-brain-feed span{font-weight:650}
#hz-brain-feed a{display:inline-block;margin-top:8px;padding:6px 0;color:#e7c57c;text-decoration:none;font-weight:600;pointer-events:auto}
body.mobile-ui #hz-brain-feed{left:8px;right:8px;width:auto;bottom:auto;top:calc(env(safe-area-inset-top) + 132px);font-size:11px}
body.mobile-ui #hz-brain-feed{display:flex;justify-content:center;gap:8px;top:calc(env(safe-area-inset-top) + 100px)}
body.mobile-ui #hz-brain-feed[hidden]{display:none}
body.mobile-ui #hz-brain-feed b,body.mobile-ui #hz-brain-feed div{display:none}
body.mobile-ui #hz-brain-feed a{margin:0;padding:7px 13px;border-radius:999px;background:#08111c99;border:1px solid #e7c57c33;-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);font-size:11px;text-shadow:none}
body.mobile-ui #hz-mobile-header button,body.mobile-ui #hz-mobile-nav>button,body.mobile-ui #mobile-primary{min-height:38px!important;height:38px!important;padding:0 14px!important;border-radius:999px!important;font-size:12px!important;font-weight:600!important;box-shadow:none!important;-webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px)}
body.mobile-ui #hz-mobile-header button,body.mobile-ui #hz-mobile-nav>button{background:#08111c99!important;border:1px solid #ffffff1c!important;color:#eef2f6!important}
body.mobile-ui #mobile-primary{background:#a9f0d9e6!important;border-color:transparent!important}
body.mobile-ui #hz-mobile-nav>button:not(#mobile-fullscreen){flex:0 0 auto!important}`;
  document.head.append(style);
  document.body.append(feed);
  const rows = feed.querySelector('div');
  function say(e) {
    const p = document.createElement('p'), who = document.createElement('span');
    who.style.color = '#' + new T.Color(palette[e.idx]).lerp(new T.Color(0xffffff), .45).getHexString();
    who.textContent = e.who + ' · ';
    p.append(who, document.createTextNode(e.note));
    rows.prepend(p);
    while (rows.children.length > 4) rows.lastElementChild.remove();
  }
  const seen = new Set(), queue = [], pings = [];
  let primedAgents = false, primedEvents = false;
  function observe(snapshot, roles, names) {
    if (!snapshot || snapshot.replay) return;
    watchTrades(snapshot);
    const found = [];
    const add = (agent, note, t, recipient) => {
      const idx = roles.findIndex(k => k.includes(agent));
      if (idx < 0 || !note || !t) return;
      const key = agent + '|' + t + '|' + String(note).slice(0, 60);
      if (seen.has(key)) return;
      seen.add(key);
      const to = recipient ? roles.findIndex(k => k.includes(recipient)) : -1;
      found.push({ idx, t, routed: to >= 0 && to !== idx, note: String(note), who: names[idx] + (to >= 0 && to !== idx ? ' → ' + names[to] : '') });
    };
    for (const list of [snapshot.transfers, snapshot.events, snapshot.chat])
      if (Array.isArray(list)) for (const e of list) if (e) add(e.agent, e.note, e.t, e.recipient);
    if (snapshot.agents) for (const [k, a] of Object.entries(snapshot.agents)) if (a) add(k, a.note, a.last);
    if (seen.size > 6000) { const keep = [...seen].slice(-3000); seen.clear(); keep.forEach(k => seen.add(k)); }
    found.sort((a, b) => Date.parse(a.t) - Date.parse(b.t));
    const hasAgents = !!snapshot.agents, hasEvents = Array.isArray(snapshot.events);
    if ((hasAgents && !primedAgents) || (hasEvents && !primedEvents)) found.slice(-4).forEach(say);
    else { queue.push(...found); if (queue.length > 40) queue.splice(0, queue.length - 40); }
    primedAgents ||= hasAgents; primedEvents ||= hasEvents;
  }
  const sparksPool = Array.from({ length: 14 }, () => {
    const g = new T.Group();
    const core = new T.Mesh(new T.SphereGeometry(.6, 12, 10), new T.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }));
    const halo = new T.Mesh(new T.SphereGeometry(1.7, 12, 10), additive(0xffffff, .4));
    g.add(core, halo); g.visible = false; root.add(g);
    return { g, halo };
  });
  let nextPing = 0;

  // Trade moments: a new call turns the brain gold, a target sets off fireworks, a stop turns it red.
  let moment = null, known = null;
  const moments = [];
  function watchTrades(snapshot) {
    if (!Array.isArray(snapshot.signals)) return;
    const next = new Map(snapshot.signals.map(s => [s.id, s.status]));
    if (known) for (const [id, status] of next) {
      const before = known.get(id);
      if (before === undefined && id > Math.max(0, ...known.keys())) moments.push('call');
      else if (before !== undefined && before !== status) {
        if (status === 'TP1' || status === 'TP2') moments.push('tp');
        else if (status === 'SL') moments.push('sl');
      }
    }
    known = new Map([...(known || []), ...next]);
  }
  const demo = new URLSearchParams(location.search).get('demo');
  if (['call', 'tp', 'sl'].includes(demo)) setTimeout(() => moments.push(demo), 9000);
  const BURSTS = 7, PER = 150, fwPos = new Float32Array(BURSTS * PER * 3), fwCol = new Float32Array(BURSTS * PER * 3), fwDir = [];
  const fwColors = [0xffd36b, 0x4fffa8, 0x4fe8ff, 0xff7ad9, 0xfff2b0, 0x9dff6b, 0xffa04f].map(c => new T.Color(c));
  for (let i = 0; i < BURSTS * PER; i++) {
    const a = Math.random() * Math.PI * 2, y = Math.random() * 2 - 1, q = Math.sqrt(1 - y * y), v = 13 + Math.random() * 7;
    fwDir.push(Math.cos(a) * q * v, y * v, Math.sin(a) * q * v);
  }
  const fwGeo = new T.BufferGeometry();
  fwGeo.setAttribute('position', new T.BufferAttribute(fwPos, 3));
  fwGeo.setAttribute('color', new T.BufferAttribute(fwCol, 3));
  const fireworks = new T.Points(fwGeo, new T.PointsMaterial({ size: 1.5, vertexColors: true, transparent: true, depthWrite: false, blending: T.AdditiveBlending, toneMapped: false }));
  fireworks.frustumCulled = false; fireworks.visible = false; root.add(fireworks);
  function drawFireworks(age) {
    fireworks.visible = age !== null;
    if (age === null) return;
    for (let b = 0; b < BURSTS; b++) {
      const u = age - b * .75, a = b * 2.4, fade = u < 0 || u > 2.6 ? 0 : (1 - u / 2.6) ** 1.5, spread = u < 0 ? 0 : (1 - Math.exp(-2.2 * u)) / 2.2;
      const c = fwColors[b], cx = Math.cos(a) * 30, cz = Math.sin(a) * 30, cy = H + 26 + (b % 3) * 9;
      for (let k = 0; k < PER; k++) {
        const i = (b * PER + k) * 3;
        fwPos[i] = cx + fwDir[i] * spread; fwPos[i + 1] = cy + fwDir[i + 1] * spread - 3.2 * Math.max(0, u) ** 2; fwPos[i + 2] = cz + fwDir[i + 2] * spread;
        fwCol[i] = c.r * fade; fwCol[i + 1] = c.g * fade; fwCol[i + 2] = c.b * fade;
      }
    }
    fwGeo.attributes.position.needsUpdate = fwGeo.attributes.color.needsUpdate = true;
  }
  const LENGTH = { call: 7000, tp: 7500, sl: 6000 }, TINT = { call: 0xffc04d, tp: 0x46f59b, sl: 0xff2f3f };
  // Flies the camera round to the brain and back. Returns 'on' while it owns the camera, 'end' once when it lets go.
  let flight = null;
  const from = new T.Vector3(), aimAt = new T.Vector3();
  function cinematic(camera, t, allowed) {
    const m = moment && moment.kind !== 'sl' && allowed ? moment : null;
    if (!m) { if (flight) { flight = null; return 'end'; } return null; }
    if (!flight || flight !== m) { flight = m; from.copy(camera.position); }
    const u = Math.min(1, (t - m.start) / LENGTH[m.kind]);
    const k = Math.sin(Math.min(1, u / .28) * Math.PI / 2) ** 2 * (1 - Math.max(0, (u - .78) / .22) ** 2);
    const far = m.kind === 'tp' ? 150 : 96, high = m.kind === 'tp' ? 64 : 52, a = Math.atan2(from.x, from.z) + u * .7;
    camera.position.set(from.x + (Math.sin(a) * far - from.x) * k, from.y + (high - from.y) * k, from.z + (Math.cos(a) * far - from.z) * k);
    aimAt.set(0, 16 + (H + (m.kind === 'tp' ? 8 : -4) - 16) * k, 0);
    camera.lookAt(aimAt);
    return 'on';
  }

  let last = 0, flashLevel = 0;
  const passed = new WeakSet();
  function update(t, active, show, hud) {
    if (!moment && moments.length) moment = { kind: moments.shift(), start: t };
    if (moment && t - moment.start >= LENGTH[moment.kind]) moment = null;
    feed.hidden = !hud || !rows.children.length;
    if (queue.length && t >= nextPing && pings.length < sparksPool.length) {
      const e = queue.shift();
      say(e);
      if (!e.routed) pings.push({ idx: e.idx, start: t });
      nextPing = t + 450;
    }
    for (let j = pings.length - 1; j >= 0; j--) if (t - pings[j].start >= 2200) {
      flashLevel = Math.max(flashLevel, .75); flashColor.value.set(palette[pings[j].idx]); pings.splice(j, 1);
    }
    sparksPool.forEach((o, j) => {
      const p = pings[j];
      o.g.visible = !!p && show;
      if (!p) return;
      cables[p.idx].power.value = Math.max(cables[p.idx].power.value, .8);
      const u = Math.min(1, (t - p.start) / 2200);
      o.g.position.copy(cables[p.idx].curve.getPointAt(u * u * (3 - 2 * u)));
      o.halo.material.color.set(palette[p.idx]);
    });
    const dt = Math.min(.1, (t - last) / 1000); last = t;
    const s = t / 1000; time.value = s;
    flashLevel *= Math.exp(-2.6 * dt);
    cables.forEach(c => { c.power.value *= Math.exp(-2.2 * dt); });
    let n = 0;
    for (const p of active) {
      if (t < p.start) continue;
      const u = Math.min(1, (t - p.start) / p.duration);
      cables[u < .5 ? p.idx : p.dest].power.value = 1;
      if (u >= .47 && !passed.has(p)) { passed.add(p); flashLevel = 1; flashColor.value.set(palette[p.idx]); }
      if (show && n < orbs.length) {
        const o = orbs[n++];
        o.g.position.copy(p.route.curve.getPointAt(u));
        o.halo.material.color.set(palette[p.idx]);
        o.g.visible = u < .4 || u > .6;
      }
    }
    for (; n < orbs.length; n++) orbs[n].g.visible = false;
    cables.forEach(c => { c.glow.material.opacity = .09 + .32 * c.power.value; });
    if (moment) {
      const u = (t - moment.start) / LENGTH[moment.kind];
      flashLevel = Math.sin(Math.min(1, u) * Math.PI) ** .5 * (moment.kind === 'sl' ? .7 + .3 * Math.sin(t * .006) : 1.25);
      flashColor.value.set(TINT[moment.kind]);
      cables.forEach(c => { c.power.value = Math.max(c.power.value, moment.kind === 'sl' ? 0 : .9); });
    }
    drawFireworks(moment?.kind === 'tp' ? (t - moment.start) / 1000 - .5 : null);
    flash.value = flashLevel;
    brain.scale.setScalar(1 + .018 * Math.sin(s * 1.6) + .055 * flashLevel);
    brain.position.y = aura.position.y = H + .7 * Math.sin(s * .7);
    rings.forEach((r, i) => { r.rotation.z = s * [.16, -.11, .07][i]; });
    sparks.rotation.y = s * .06;
  }
  return { root, avenue: ave, route, update, observe, cinematic, hide: () => { feed.hidden = true; } };
}
