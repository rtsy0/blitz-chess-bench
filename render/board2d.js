import { FILES, sq, ease, lerp, parseFen, rng } from './common.js';

const THEMES = {
  green: ['#ebecd0', '#739552', 'rgba(255,255,51,.5)'],
  brown: ['#f0d9b5', '#b58863', 'rgba(205,210,106,.65)'],
  blue: ['#dee3e6', '#8ca2ad', 'rgba(155,199,0,.45)'],
  purple: ['#efe8f5', '#9a7fb8', 'rgba(255,214,90,.55)'],
  slate: ['#d6d9de', '#6d7785', 'rgba(120,200,255,.5)'],
};
let ctx, clip, view, img, W, H;

export async function setup(c, canvas) {
  clip = c; view = c.view; W = canvas.width = c.width; H = canvas.height = c.height;
  ctx = canvas.getContext('2d'); img = {};
  await Promise.all([...'KQRBNP'].flatMap(p => ['w', 'b'].map(async s => {
    // Rasterise the SVG at a fixed size: some sets carry no intrinsic width.
    let svg = await (await fetch(`/assets/pieces/${view.pieces}/${s}${p}.svg`)).text();
    const head = svg.match(/<svg[^>]*>/)[0];
    let h2 = head;
    if (!/viewBox/.test(head)) {
      const w = parseFloat(head.match(/\bwidth="([\d.]+)/)[1]), h = parseFloat(head.match(/\bheight="([\d.]+)/)[1]);
      h2 = h2.replace('<svg', `<svg viewBox="0 0 ${w} ${h}"`);
    }
    h2 = h2.replace(/\s(width|height)="[^"]*"/g, '').replace('<svg', '<svg width="256" height="256"');
    const im = new Image(); im.src = URL.createObjectURL(new Blob([svg.replace(head, h2)], { type: 'image/svg+xml' }));
    await im.decode(); img[s === 'w' ? p : p.toLowerCase()] = im;
  })));
}

// The board fills the page, or sits small inside a stream layout when view.stream is set.
let BAR, flipped;
const S = () => view.stream ? view.stream.square : (H - 72) / 8;
const X0 = () => view.stream ? view.stream.x : (W - 8 * S()) / 2;
const Y0 = () => view.stream ? view.stream.y : BAR;
function xy(name) {
  let [f, r] = sq(name);
  if (flipped) { f = 7 - f; r = 7 - r; }
  return [X0() + f * S(), Y0() + (7 - r) * S()];
}

function clockText(t) {
  const m = Math.floor(t / 60), s = t - 60 * m;
  return t < 20 ? `0:${s.toFixed(1).padStart(4, '0')}` : `${m}:${String(Math.floor(s)).padStart(2, '0')}`;
}

function bar(y, name, time, active, dark) {
  const w = 8 * S(), z = BAR / 36, x = X0();
  ctx.fillStyle = '#262421'; ctx.fillRect(view.stream ? x : 0, y, view.stream ? w : W, BAR);
  ctx.fillStyle = '#7d7a75'; ctx.fillRect(x, y + 6 * z, 24 * z, 24 * z);
  ctx.fillStyle = '#e8e6e3'; ctx.font = `600 ${14 * z}px "DejaVu Sans", sans-serif`; ctx.textBaseline = 'middle'; ctx.textAlign = 'left';
  ctx.fillText(name, x + 34 * z, y + BAR / 2);
  const bw = 78 * z, bx = x + w - bw;
  ctx.fillStyle = dark ? (active ? '#3c3936' : '#312e2b') : (active ? '#ffffff' : '#9d9a96');
  ctx.fillRect(bx, y + 5 * z, bw, 26 * z);
  ctx.fillStyle = dark ? '#ffffff' : '#262421'; ctx.font = `700 ${15 * z}px "DejaVu Sans Mono", monospace`; ctx.textAlign = 'right';
  ctx.fillText(clockText(time), bx + bw - 8 * z, y + BAR / 2 + 1);
}

// Everything around a small board on a stream: backdrop, webcam and chat. None of it hints at the moves.
const CHAT = ['lets gooo', 'what a game', 'first time here, hi', 'the clock!!', 'coffee break when', 'gg', 'so fast lol', 'hello from Lisbon', 'song name?', 'he is cooking', 'my grandma plays like this', 'LUL', 'nerves of steel', 'follow for more', 'sound is fine now', 'wow', 'hi mom', 'too quick for me', 'no way', 'chill music pls'];
function stream(t) {
  const st = view.stream, r = rng(st.seed), hue = st.hue;
  const g = ctx.createLinearGradient(0, 0, W, H); g.addColorStop(0, `hsl(${hue},45%,22%)`); g.addColorStop(1, `hsl(${hue + 60},50%,12%)`); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  for (let i = 0; i < 26; i++) { const x = r() * W, y = (r() * H + t * (6 + r() * 14)) % H, q = 6 + r() * 26; ctx.fillStyle = `hsla(${hue + 90 * r()},60%,60%,.10)`; ctx.fillRect(x, y, q, q); }
  if (!st.cam) return;
  const [cx, cy, cw, ch] = st.cam; ctx.fillStyle = `hsl(${hue + 180},18%,30%)`; ctx.fillRect(cx, cy, cw, ch);
  ctx.save(); ctx.beginPath(); ctx.rect(cx, cy, cw, ch); ctx.clip(); const bob = Math.sin(t * 1.7) * 3, lean = Math.sin(t * .6) * 6;
  ctx.fillStyle = `hsl(${hue + 200},30%,20%)`; ctx.beginPath(); ctx.ellipse(cx + cw / 2 + lean, cy + ch * 1.05 + bob, cw * .36, ch * .38, 0, 0, 7); ctx.fill();
  ctx.fillStyle = st.skin; ctx.beginPath(); ctx.ellipse(cx + cw / 2 + lean * 1.4, cy + ch * .47 + bob, cw * .15, ch * .22, 0, 0, 7); ctx.fill();
  ctx.strokeStyle = '#15151a'; ctx.lineWidth = 6; ctx.beginPath(); ctx.arc(cx + cw / 2 + lean * 1.4, cy + ch * .45 + bob, cw * .17, Math.PI, 0); ctx.stroke(); ctx.restore();
  ctx.strokeStyle = `hsl(${hue},80%,65%)`; ctx.lineWidth = 3; ctx.strokeRect(cx, cy, cw, ch);
  const [tx, ty, tw, th] = st.chat; ctx.fillStyle = 'rgba(0,0,0,.45)'; ctx.fillRect(tx, ty, tw, th); ctx.save(); ctx.beginPath(); ctx.rect(tx, ty, tw, th); ctx.clip();
  ctx.font = '12px "DejaVu Sans", sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic'; const shown = Math.floor(t / 1.3) + 20;
  for (let i = 0; i < 28; i++) { const n = shown - i, q = rng(st.seed + n * 31); const c = q() * 360, line = CHAT[Math.floor(q() * CHAT.length)], y = ty + th - 10 - i * 19; ctx.fillStyle = `hsl(${c},70%,68%)`; ctx.fillRect(tx + 8, y - 9, 9, 9); ctx.fillStyle = '#ddd'; ctx.fillText(line, tx + 23, y); }
  ctx.restore();
}

function arrow(a, b, color) {
  const s = S(), [ax, ay] = xy(a).map(v => v + s / 2), [bx, by] = xy(b).map(v => v + s / 2);
  const ang = Math.atan2(by - ay, bx - ax), h = s * .42, len = Math.hypot(bx - ax, by - ay) - h;
  ctx.save(); ctx.translate(ax, ay); ctx.rotate(ang); ctx.fillStyle = color;
  ctx.fillRect(s * .3, -s * .1, len - s * .3, s * .2);
  ctx.beginPath(); ctx.moveTo(len, -s * .26); ctx.lineTo(len + h, 0); ctx.lineTo(len, s * .26); ctx.fill(); ctx.restore();
}

export function render(t) {
  BAR = view.stream ? Math.max(16, Math.round(S() * .72)) : 36; flipped = view.flipped !== ((view.flips ?? []).filter(x => t >= x).length % 2 === 1);
  const s = S(), [light, dark, hl] = THEMES[view.theme];
  const pieces = parseFen(clip.start_fen);
  let last = null, moving = [], clocks = { w: view.clock, b: view.clock }, prev = 0;
  let turn = clip.events[0].color;
  for (const e of clip.events) {
    const land = e.t1, start = Math.max(e.t0, e.t1 - .3);   // the slide is short, as on a real site
    if (t < start) break;
    const k = ease((t - start) / (land - start)), p = pieces[e.frm];
    const steps = [[e.frm, e.to, p], ...(e.rook ? [[e.rook[0], e.rook[1], pieces[e.rook[0]]]] : [])];
    for (const [a] of steps) delete pieces[a];
    if (k >= 1) {
      if (e.captured) delete pieces[e.captured];
      steps.forEach(([, b, q], i) => pieces[b] = i === 0 && e.promotion ? (e.color === 'w' ? e.promotion.toUpperCase() : e.promotion) : q);
    } else moving = steps.map(([a, b, q]) => [a, b, q, k]);
    last = e;
  }
  for (const e of clip.events) {
    const end = Math.min(t, e.t1); if (end > prev) clocks[e.color] -= end - prev;
    if (t < e.t1) { turn = e.color; prev = end; break; }
    prev = e.t1; turn = e.color === 'w' ? 'b' : 'w';
  }
  if (t > prev) clocks[turn] -= t - prev;

  if (view.stream) stream(t); else { ctx.fillStyle = '#302e2b'; ctx.fillRect(0, 0, W, H); }
  const y0 = Y0(), y1 = Y0() + 8 * S();
  bar(y0 - BAR, flipped ? view.names.w : view.names.b, flipped ? clocks.w : clocks.b, turn === (flipped ? 'w' : 'b'), !flipped);
  bar(y1, flipped ? view.names.b : view.names.w, flipped ? clocks.b : clocks.w, turn === (flipped ? 'b' : 'w'), flipped);
  for (let f = 0; f < 8; f++) for (let r = 0; r < 8; r++) {
    const n = FILES[f] + (r + 1), [x, y] = xy(n);
    ctx.fillStyle = (f + r) % 2 ? light : dark; ctx.fillRect(x, y, s + .5, s + .5);
    if (view.highlight && last && (n === last.frm || n === last.to)) { ctx.fillStyle = hl; ctx.fillRect(x, y, s + .5, s + .5); }
    if (view.coords) {
      const bottom = flipped ? r === 7 : r === 0, left = flipped ? f === 7 : f === 0;
      ctx.fillStyle = (f + r) % 2 ? dark : light; ctx.font = '700 11px "DejaVu Sans", sans-serif'; ctx.textBaseline = 'alphabetic';
      if (left) { ctx.textAlign = 'left'; ctx.fillText(r + 1, x + 3, y + 13); }
      if (bottom) { ctx.textAlign = 'right'; ctx.fillText(FILES[f], x + s - 3, y + s - 4); }
    }
  }
  const draw = (p, x, y) => ctx.drawImage(img[p], x + s * .04, y + s * .04, s * .92, s * .92);
  for (const [n, p] of Object.entries(pieces)) draw(p, ...xy(n));
  for (const [a, b, p, k] of moving) { const [ax, ay] = xy(a), [bx, by] = xy(b); draw(p, lerp(ax, bx, k), lerp(ay, by, k)); }
  // Viewer-drawn marks: clutter that carries no information about the moves.
  for (const m of view.marks || []) if (t >= m.t0 && t < m.t1) {
    if (m.to) arrow(m.from, m.to, 'rgba(255,170,0,.72)');
    else { const [x, y] = xy(m.from); ctx.strokeStyle = 'rgba(21,120,27,.8)'; ctx.lineWidth = s * .07; ctx.beginPath(); ctx.arc(x + s / 2, y + s / 2, s * .45, 0, 7); ctx.stroke(); }
  }
}
export const visibility = () => null;
