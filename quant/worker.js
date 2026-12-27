importScripts('engine.js');
const sets = {};
onmessage = ({ data: m }) => {
  try {
    if (m.op === 'data') { sets[m.key] = m.d; return postMessage({ id: m.id, ok: 1 }); }
    const f = sets[m.key], a = m.from || 0, b = m.to == null ? f.t.length : m.to, d = a || b < f.t.length ? { t: f.t.slice(a, b), o: f.o.slice(a, b), h: f.h.slice(a, b), l: f.l.slice(a, b), c: f.c.slice(a, b) } : f;
    if (m.op === 'run') { const r = HQ.run(m.code, d, m.tf, m.opt); r.from = a; return postMessage({ id: m.id, ok: 1, r }); }
    if (m.op === 'study') return postMessage({ id: m.id, ok: 1, r: { mc: HQ.monte(m.trades, m.cap), prop: HQ.prop(m.trades, d.t, m.rule) } });
  } catch (e) { postMessage({ id: m.id, err: e.message, line: e.line }); }
};
