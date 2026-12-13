// Boardroom display. The server's weighted support is distinct from the raw vote count.
const gold = '#ffd18b', mint = '#58f3cb', coral = '#ff7088', ice = '#f2f8ff', steel = '#95afcc';
const rule = '#35516d', dark = '#071529';
const tone = value => ({ BULLISH: mint, BEARISH: coral, BUY: mint, SELL: coral, TAKE: mint, SKIP: coral })[value] || gold;
const price = value => value != null && Number.isFinite(+value) ? (+value).toFixed(2) : '—';
const fraction = pct => Math.max(0, Math.min(1, Number(pct) / 100 || 0));
const london = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Europe/London', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'
});

export function drawBriefing(ctx, data, council) {
  ctx.save();
  ctx.setTransform(ctx.canvas.width / 1400, 0, 0, ctx.canvas.height / 600, 0, 0);
  ctx.textBaseline = 'middle';
  function text(str, x, y, size, color, width, align='left', mono=false) {
    ctx.textAlign = align;
    ctx.fillStyle = color;
    ctx.font = mono ? 'bold ' + size + 'px monospace' : '800 ' + size + 'px Inter, Arial, sans-serif';
    ctx.fillText(String(str ?? '—'), x, y, width);
  }
  function rect(x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(x, y, w, h);
  }
  const gradient = ctx.createRadialGradient(531,286,30,531,286,866);
  gradient.addColorStop(0, '#133656');
  gradient.addColorStop(0.5, dark);
  gradient.addColorStop(1, '#050e1b');
  rect(0, 0, 1400, 600, gradient);
  rect(42, 99, 1316, 2, rule);
  rect(42, 97, 305, 6, gold);
  rect(42, 487, 1316, 2, rule);
  text('COUNCIL', 40, 57, 57, gold, 300);
  text('XAUUSD', 360, 57, 36, ice, 190, 'left', true);
  const label = data.preview ? 'DEMO' : data.sim || council?.sim ? 'SIMULATION' : '';
  if (label) {
    rect(575, 34, 215, 45, gold);
    text(label, 683, 58, 28, dark, 195, 'center', true);
  }
  if (council) {
    const date = new Date(council.t);
    text('LAST VOTE' + (isNaN(+date) ? '' : '   ' + london.format(date).toUpperCase() + ' UK'),
      1355, 57, 30, ice, 530, 'right', true);
    decision(ctx, data, council, text, rect);
  } else {
    text('STANDING BY', 1355, 57, 39, ice, 510, 'right');
    market(ctx, data, text, rect);
  }
  ctx.restore();
}

function decision(ctx, data, c, text, rect) {
  const color = tone(c.verdict);
  text('VERDICT', 45, 155, 29, steel, 245, 'left', true);
  ctx.shadowBlur = 20;
  ctx.shadowColor = color + '55';
  text(c.verdict, 37, 242, 110, color, 315);
  ctx.shadowBlur = 0;
  text(c.side, 45, 346, 44, tone(c.side), 120);
  text('ENTRY', 186, 347, 27, steel, 135, 'left', true);
  text(price(c.entry), 41, 417, 65, ice, 290, 'left', true);

  // Illuminated dial and independently weighted tally.
  const turn = Math.PI * 2, start = -Math.PI / 2;
  ctx.save();
  ctx.translate(538,295);
  function arc(radius, width, value, ink) {
    ctx.strokeStyle = ink;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.arc(0, 0, radius, start, start + turn * value);
    ctx.stroke();
  }
  arc(136, 17, 1, '#2b4c6e');
  ctx.shadowBlur = 17;
  ctx.shadowColor = color + '70';
  arc(136, 17, fraction(c.support), color);
  ctx.shadowBlur = 0;
  ctx.setLineDash([2.6, 2 * Math.PI * 157 / 100 - 2.6]);
  arc(157, 10, 1, steel);
  ctx.restore();
  text(c.support == null ? '—' : c.support + '%', 538, 278, 85, ice, 214, 'center');
  text('SUPPORT', 538, 344, 29, gold, 184, 'center', true);

  const votes = c.votes || [];
  const groups = [[], [], []];
  for (const v of votes) {
    const i = v.veto ? 1 : v.dir === 'NEUTRAL' ? 2 : v.dir === c.side ? 0 : 1;
    groups[i].push(v);
  }
  const colors = [mint, coral, steel];
  const titles = ['FOR', 'AGAINST', 'NEUTRAL'];
  const signs = ['+', '−', '·'];
  rect(750, 178, 605, 1.5, rule);
  const rows = Math.max(5, Math.ceil(votes.length / 3));
  const step = 279 / rows;
  const size = Math.min(30, step * .63);
  let cursor = 0;
  groups.forEach((group, i) => {
    const color = colors[i];
    text(group.length + ' ' + titles[i], 750 + i*212, 153, 29, color, 187, 'left', true);
    for (const v of group) {
      const x = 750 + 212 * (cursor % 3), y = 214 + step * Math.floor(cursor / 3);
      const code = data.agents?.[v.agent]?.code || v.agent?.slice(0,4).toUpperCase();
      text(signs[i], x, y, size, color, 19, 'left', true);
      text(code, x+21, y, size, ice, 72, 'left', true);
      text(v.veto ? 'VETO' : v.conf != null ? v.conf+'%' : '—', x+180, y, size, color, 85, 'right', true);
      rect(x, y+size*.64, 180, 4, rule);
      rect(x, y+size*.64, 180*fraction(v.conf), 4, color);
      cursor++;
    }
  });

  const levels = [['RISK', c.risk_pct != null ? c.risk_pct+'%' : '—', ice]];
  if (c.sl != null) levels.push(['STOP', price(c.sl), coral]);
  if (c.tp1 != null) levels.push(['TP1', price(c.tp1), mint]);
  if (c.tp2 != null) levels.push(['TP2', price(c.tp2), mint]);
  const left = 1368 - levels.length * 190;
  text(c.strat || 'XAUUSD', 42, 528, 36, ice, left-80);
  text([c.tf && c.tf+' MIN', c.regime].filter(Boolean).join('  /  '), 45, 570, 24, gold, left-80, 'left', true);
  levels.forEach(([name, value, color], i) => {
    const x = left + 190*i;
    rect(x, 511, 2, 66, rule);
    text(name, x+20, 523, 23, steel, 160, 'left', true);
    text(value, x+20, 565, 34, color, 160, 'left', true);
  });
}

function market(ctx, data, text, rect) {
  text('GOLD SPOT', 44, 163, 31, steel, 295, 'left', true);
  text(data.price, 39, 252, 101, ice, 410);
  text('MARKET BIAS', 45, 354, 28, steel, 352, 'left', true);
  text(data.bias, 42, 425, 62, tone(data.bias), 405);
  text('MARKET  /  ' + data.market, 44, 547, 32, gold, 418, 'left', true);
  text('XAUUSD    5 MIN', 1355, 547, 33, ice, 430, 'right', true);
  const bars = (data.series?.[5] || []).slice(-56);
  if (!bars.length) {
    text('AWAITING PRICES', 925, 302, 37, steel, 750, 'center', true);
    return;
  }
  const high = Math.max(...bars.map(b => b.high)), low = Math.min(...bars.map(b => b.low));
  const y = p => 450 - 304 * (p-low)/(high-low || 1);
  const stride = 748/56;
  for (let i=0; i<=4; ++i) {
    rect(496, 146+i*76, 750, 1.5, rule);
    text(price(high-(high-low)*i/4), 1359, 146+i*76, 22, steel, 103, 'right', true);
  }
  for (let i=0; i<=7; ++i) rect(496+i*8*stride, 146, 1, 304, rule);
  ctx.shadowBlur = 9;
  bars.forEach((bar,i) => {
    const x = 1244 - (bars.length-i-.5)*stride;
    const color = bar.close >= bar.open ? mint : coral;
    const top = y(Math.max(bar.open,bar.close));
    ctx.shadowColor = color+'77';
    rect(x-1, y(bar.high), 2.2, Math.max(2,y(bar.low)-y(bar.high)), color);
    rect(x-4.8, top, 9.6, Math.max(3,Math.abs(y(bar.open)-y(bar.close))), color);
  });
}
