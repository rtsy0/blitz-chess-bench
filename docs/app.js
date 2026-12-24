"use strict";
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const NS = "http://www.w3.org/2000/svg", SHORT = { low: "L", medium: "M", high: "H", xhigh: "X", max: "Mx" };
const svg = (tag, attrs = {}, parent, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; parent?.append(e); return e; };
const el = (tag, props = {}, parent, text) => { const e = document.createElement(tag); for (const k in props) k in e && k !== "style" ? (e[k] = props[k]) : e.setAttribute(k, props[k]); if (text != null) e.textContent = text; parent?.append(e); return e; };
const pct = x => `${(100 * x).toFixed((x > 0 && x < .1) || (x >= .99 && x < 1) ? 1 : 0)}%`;
const usdTick = x => `$${x >= 1 ? x : +x.toPrecision(2)}`;
const usd = x => x >= 10 ? `$${x.toFixed(0)}` : x >= .1 ? `$${x.toFixed(2)}` : `$${x.toFixed(3)}`;
const kilo = x => x >= 9950 ? `${Math.round(x / 1000)}k` : x >= 1000 ? `${(x / 1000).toFixed(1)}k` : `${Math.round(x)}`;
const clock = s => s < 90 ? `${Math.round(s)}s` : `${(s / 60).toFixed(1)}m`;
const ORDER = ["claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-haiku-5-5", "gemini-helium"];
const color = id => `var(--m${ORDER.indexOf(id)})`;
const S = { track: "both", hidden: new Set(), noEffort: new Set(), log: { cost: true, time: true }, best: { cost: false, time: false }, sort: ["score", -1], hot: null };
let D, name = {};

const runs = () => D.runs.filter(r => !S.hidden.has(r.model) && !S.noEffort.has(r.effort)).map(r => ({ model: r.model, effort: r.effort, ...r[S.track] }));
const lines = () => ORDER.filter(m => !S.hidden.has(m)).map(m => ({ model: m, pts: runs().filter(r => r.model === m) })).filter(l => l.pts.length);

/* tooltip */
function tip(r, x, y) {
  const t = $("#tip"); t.replaceChildren();
  const h = el("strong", {}, t); el("i", { style: `background:${color(r.model)}` }, h); h.append(`${name[r.model]}, ${r.effort}`);
  const rows = [["Score", pct(r.score)], ["95% range", `${pct(r.range[0])} to ${pct(r.range[1])}`], ["Perfect clips", `${r.perfect} of ${r.clips}`], ["Cost per clip", usd(r.cost)], ["Time per clip", clock(r.seconds)], ["Output tokens", kilo(r.tokens)]];
  if (r.unanswered) rows.push(["Ran out before answering", `${r.unanswered} of ${r.clips}`]);
  for (const [k, v] of rows) { const d = el("div", {}, t); el("span", {}, d, k); el("b", {}, d, v); }
  t.hidden = false;
  const w = t.offsetWidth, hh = t.offsetHeight;
  t.style.left = `${Math.max(8, x + 16 + w > innerWidth ? x - w - 16 : x + 16)}px`;
  t.style.top = `${Math.max(8, Math.min(innerHeight - hh - 8, y - hh / 2))}px`;
}
const hideTip = () => { $("#tip").hidden = true; };
const heat = (root, m) => $$(".series", root).forEach(g => g.classList.toggle("dim", !!m && g.dataset.m !== m));
function hoverable(node, r, root) {
  node.setAttribute("tabindex", "0"); node.setAttribute("role", "img");
  node.setAttribute("aria-label", `${name[r.model]}, ${r.effort} effort: score ${pct(r.score)}, ${usd(r.cost)} and ${kilo(r.tokens)} output tokens per clip`);
  node.addEventListener("focus", () => { const b = node.getBoundingClientRect(); tip(r, b.x + b.width / 2, b.y + b.height / 2); heat(root, r.model); });
  node.addEventListener("blur", () => { hideTip(); heat(root, null); });
}

/* scatter: one measure against score */
function ticksFor(lo, hi, log) {
  if (log) { const out = []; for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const k of [1, 2, 5]) { const v = k * 10 ** e; if (v >= lo * .999 && v <= hi * 1.001) out.push(v); } return out; }
  const raw = hi / 6, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map(k => k * p).find(s => s >= raw), out = []; for (let v = 0; v <= hi * 1.001; v += step) out.push(v); return out;
}
function scatter(id, key, fmt, label) {
  const box = $(`#${id} .plot`), W = box.clientWidth, H = box.clientHeight, small = W < 620; box.replaceChildren();
  const ls = lines(), all = ls.flatMap(l => l.pts); if (!all.length) return empty(box);
  const s = svg("svg", { viewBox: `0 0 ${W} ${H}` }, box), log = S.log[id];
  const L = small ? 38 : 56, R = small ? 14 : 176, T = 30, B = 52, xs = all.map(r => r[key]);
  const lo = log ? Math.min(...xs) / 1.25 : 0, hi = Math.max(...xs) * (log ? 1.25 : 1.05), f = log ? Math.log10 : v => v;
  const X = v => L + (f(v) - f(lo)) / (f(hi) - f(lo)) * (W - L - R), Y = v => H - B - v * (H - T - B);
  svg("text", { x: L, y: 14 }, s, "Score");
  for (const v of [0, .2, .4, .6, .8, 1]) { svg("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: v ? "gridl" : "axis" }, s); svg("text", { x: L - 10, y: Y(v) + 4, "text-anchor": "end" }, s, `${v * 100}%`); }
  let last = -99; for (const v of ticksFor(lo, hi, log)) { const x = X(v); if (x - last < 46) continue; last = x; svg("line", { x1: x, x2: x, y1: H - B, y2: H - B + 4, class: "axis" }, s); svg("text", { x, y: H - B + 19, "text-anchor": "middle" }, s, fmt(v)); }
  svg("text", { x: L + (W - L - R) / 2, y: H - 6, "text-anchor": "middle", class: "ink2" }, s, log ? `${label}, log scale` : label);
  if (S.best[id]) {
    let top = -1; const front = [...all].sort((a, b) => a[key] - b[key] || b.score - a.score).filter(r => r.score > top && (top = r.score, true));
    svg("path", { d: front.map((r, i) => i ? `H${X(r[key])}V${Y(r.score)}` : `M${X(r[key])} ${Y(r.score)}`).join(""), fill: "none", stroke: "var(--fg2)", "stroke-width": 1.5, "stroke-dasharray": "6 4" }, s);
  }
  for (const l of [...ls].reverse()) {
    const g = svg("g", { class: "series" }, s); g.dataset.m = l.model;
    svg("path", { d: l.pts.map((r, i) => `${i ? "L" : "M"}${X(r[key])} ${Y(r.score)}`).join(""), fill: "none", stroke: color(l.model), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, g);
    for (const r of l.pts) hoverable(svg("circle", { cx: X(r[key]), cy: Y(r.score), r: 5, fill: color(l.model), stroke: "var(--bg)", "stroke-width": 2 }, g), r, s);
  }
  if (small) legend(box, ls); else {
    const tags = ls.map(l => { const r = l.pts.at(-1); return { l, x: X(r[key]), y0: Y(r.score), y: Y(r.score) }; }).sort((a, b) => a.y - b.y);
    for (let k = 0; k < 60; k++) for (let i = 1; i < tags.length; i++) { const d = 24 - (tags[i].y - tags[i - 1].y); if (d > 0) { tags[i].y += d / 2; tags[i - 1].y -= d / 2; } }
    for (let i = 0, y = T - 4; i < tags.length; i++) { tags[i].y = Math.max(tags[i].y, y); y = tags[i].y + 24; }
    for (let i = tags.length - 1, y = H - B; i >= 0; i--) { tags[i].y = Math.min(tags[i].y, y); y = tags[i].y - 24; }
    for (const t of tags) {
      const g = svg("g", { class: "series" }, s); g.dataset.m = t.l.model;
      svg("path", { d: `M${t.x + 8} ${t.y0}L${W - R + 10} ${t.y}`, stroke: "var(--line2)", fill: "none" }, g);
      svg("circle", { cx: W - R + 20, cy: t.y, r: 4.5, fill: color(t.l.model) }, g); svg("text", { x: W - R + 32, y: t.y + 4.5, class: "name" }, g, name[t.l.model]);
      g.addEventListener("pointerenter", () => heat(s, t.l.model)); g.addEventListener("pointerleave", () => heat(s, null));
    }
  }
  s.addEventListener("pointermove", e => {
    const b = s.getBoundingClientRect(), x = e.clientX - b.x, y = e.clientY - b.y; if (x > W - R + 8) return hideTip();
    let hit = null, d = 40; for (const r of all) { const q = Math.hypot(X(r[key]) - x, Y(r.score) - y); if (q < d) { d = q; hit = r; } }
    if (hit) { tip(hit, e.clientX, e.clientY); heat(s, hit.model); } else { hideTip(); heat(s, null); }
  });
  s.addEventListener("pointerleave", () => { hideTip(); heat(s, null); });
}
function legend(box, ls) {
  box.parentElement.querySelector(".legend")?.remove();
  const g = el("div", { className: "legend" }); for (const l of ls) { const e = el("span", {}, g); el("i", { style: `background:${color(l.model)}` }, e); e.append(name[l.model]); } box.before(g);
}
function empty(box) { el("div", { className: "empty" }, box, "Pick at least one model and one effort level."); }

/* bars grouped by model */
function bars(id, key, fmt) {
  const box = $(`#${id} .plot`); box.classList.add("bars"); box.replaceChildren();
  const ls = lines().sort((a, b) => Math.max(...a.pts.map(p => p[key])) - Math.max(...b.pts.map(p => p[key]))); if (!ls.length) return empty(box);
  const W = box.clientWidth, top = Math.max(...ls.flatMap(l => l.pts.map(p => p[key]))), small = innerWidth <= 900;
  const bar = (s, g, r, x, y, w, h, d) => { const a = svg("path", { d, fill: color(r.model) }, g); const hit = svg("rect", { x, y, width: w, height: h, fill: "transparent" }, g); hoverable(hit, r, s); hit.addEventListener("pointermove", e => { tip(r, e.clientX, e.clientY); a.setAttribute("opacity", .8); }); hit.addEventListener("pointerleave", () => { hideTip(); a.removeAttribute("opacity"); }); };
  if (small) {
    const row = 20, H = ls.reduce((n, l) => n + 38 + l.pts.length * row, 0), s = svg("svg", { viewBox: `0 0 ${W} ${H}` }, box); let y = 0;
    for (const l of ls) {
      const g = svg("g", { class: "series" }, s); svg("text", { x: 0, y: y + 18, class: "name" }, g, name[l.model]); y += 28;
      for (const r of l.pts) { const w = Math.max(2, r[key] / top * (W - 112)), k = Math.min(4, w); svg("text", { x: 0, y: y + 13 }, g, r.effort); svg("text", { x: 56 + w + 7, y: y + 13, class: "val" }, g, fmt(r[key])); bar(s, g, r, 0, y, W, row, `M56 ${y + 3}h${w - k}q${k} 0 ${k} ${k}v${14 - 2 * k}q0 ${k} -${k} ${k}h-${w - k}z`); y += row; }
      y += 10;
    }
    return;
  }
  const H = box.clientHeight, s = svg("svg", { viewBox: `0 0 ${W} ${H}` }, box), L = 52, T = 24, B = 54, ticks = ticksFor(0, top, false), hi = Math.max(top, ticks.at(-1)), Y = v => H - B - v / hi * (H - T - B);
  for (const v of ticks) { svg("line", { x1: L, x2: W, y1: Y(v), y2: Y(v), class: v ? "gridl" : "axis" }, s); svg("text", { x: L - 10, y: Y(v) + 4, "text-anchor": "end" }, s, id === "price" ? usdTick(v) : fmt(v)); }
  const n = ls.reduce((k, l) => k + Math.max(l.pts.length, 2.4), 0) + ls.length * .9, slot = Math.min(44, (W - L) / n), bw = Math.min(24, slot - 3); let x = L + Math.max(0, (W - L - slot * n) / 2) + slot * .45;
  for (const l of ls) {
    const g = svg("g", { class: "series" }, s), span = Math.max(l.pts.length, 2.4) * slot; let bx = x + (span - l.pts.length * slot) / 2;
    for (const r of l.pts) {
      const h = Math.max(2, H - B - Y(r[key])), k = Math.min(4, h), x0 = bx + (slot - bw) / 2, y0 = H - B;
      bar(s, g, r, bx, T, slot, H - B - T + 20, `M${x0} ${y0}v-${h - k}q0 -${k} ${k} -${k}h${bw - 2 * k}q${k} 0 ${k} ${k}v${h - k}z`);
      svg("text", { x: bx + slot / 2, y: y0 - h - 6, "text-anchor": "middle", class: "val" }, g, slot < 30 ? fmt(r[key]).replace("$0.", "$.") : fmt(r[key])); svg("text", { x: bx + slot / 2, y: y0 + 16, "text-anchor": "middle" }, g, SHORT[r.effort]); bx += slot;
    }
    svg("text", { x: x + span / 2, y: H - 14, "text-anchor": "middle", class: "name" }, g, name[l.model]); x += span + slot * .9;
  }
}

/* small multiples: score per level across effort */
function levels() {
  const box = $("#levels .plot"); box.replaceChildren(); const ls = lines(); legend(box, ls); if (!ls.length) return empty(box);
  const ef = D.efforts.filter(e => !S.noEffort.has(e));
  D.levels.forEach((lv, i) => {
    const c = el("div", {}, box), W = c.clientWidth, H = c.clientHeight, s = svg("svg", { viewBox: `0 0 ${W} ${H}` }, c), L = 38, T = 28, B = 24, R = 12;
    const X = e => ef.length < 2 ? (L + W - R) / 2 : L + 14 + ef.indexOf(e) * (W - L - R - 28) / (ef.length - 1), Y = v => H - B - v * (H - T - B);
    svg("text", { x: 0, y: 14, class: "name" }, s, lv);
    for (const v of [0, .5, 1]) { svg("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), class: v ? "gridl" : "axis" }, s); svg("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end" }, s, `${v * 100}%`); }
    for (const e of ef) svg("text", { x: X(e), y: H - 6, "text-anchor": "middle" }, s, W < 300 ? SHORT[e] : e);
    const pts = [];
    for (const l of [...ls].reverse()) {
      const g = svg("g", { class: "series" }, s); g.dataset.m = l.model;
      svg("path", { d: l.pts.map((r, k) => `${k ? "L" : "M"}${X(r.effort)} ${Y(r.levels[i])}`).join(""), fill: "none", stroke: color(l.model), "stroke-width": 2, "stroke-linejoin": "round" }, g);
      for (const r of l.pts) { svg("circle", { cx: X(r.effort), cy: Y(r.levels[i]), r: 4, fill: color(l.model), stroke: "var(--bg)", "stroke-width": 2 }, g); pts.push(r); }
    }
    s.addEventListener("pointermove", e => {
      const b = s.getBoundingClientRect(), x = e.clientX - b.x, near = ef.reduce((a, q) => Math.abs(X(q) - x) < Math.abs(X(a) - x) ? q : a), t = $("#tip"); t.replaceChildren();
      el("strong", {}, t, `${lv}, ${near} effort`);
      for (const r of pts.filter(p => p.effort === near).sort((p, q) => q.levels[i] - p.levels[i])) { const d = el("div", {}, t), n = el("span", {}, d); el("i", { style: `display:inline-block;width:12px;height:2px;margin:0 8px 4px 0;background:${color(r.model)}` }, n); n.append(name[r.model]); el("b", {}, d, pct(r.levels[i])); }
      t.hidden = false; const w = t.offsetWidth, h = t.offsetHeight; t.style.left = `${Math.max(8, e.clientX + 16 + w > innerWidth ? e.clientX - w - 16 : e.clientX + 16)}px`; t.style.top = `${Math.max(8, Math.min(innerHeight - h - 8, e.clientY - h / 2))}px`;
    });
    s.addEventListener("pointerleave", hideTip);
  });
}

/* table */
const COLS = () => [["Model", r => ORDER.indexOf(r.model), r => name[r.model], "model"], ["Effort", r => D.efforts.indexOf(r.effort), r => r.effort, "effort"], ["Score", r => r.score, r => pct(r.score), "score"], ["95% range", r => r.range[0], r => `${pct(r.range[0])} to ${pct(r.range[1])}`, "range"],
  ...D.levels.map((l, i) => [l, r => r.levels[i], r => pct(r.levels[i]), `l${i}`]), ["Perfect clips", r => r.perfect, r => `${r.perfect}/${r.clips}`, "perfect"], ["No answer", r => r.unanswered, r => r.unanswered || "–", "none"], ["Tokens", r => r.tokens, r => kilo(r.tokens), "tokens"], ["Time", r => r.seconds, r => clock(r.seconds), "time"], ["Cost", r => r.cost, r => usd(r.cost), "cost"]];
function table() {
  const t = $("#table table"); t.replaceChildren(); const cols = COLS(), [by, dir] = S.sort, get = cols.find(c => c[3] === by)[1];
  const hr = el("tr", {}, el("thead", {}, t));
  for (const c of cols) { const th = el("th", { scope: "col" }, hr); if (c[3] === by) th.setAttribute("aria-sort", dir < 0 ? "descending" : "ascending"); el("button", { onclick: () => { S.sort = [c[3], c[3] === by ? -dir : c[3] === "model" || c[3] === "effort" ? 1 : -1]; table(); } }, th, c[0]); }
  const tb = el("tbody", {}, t);
  for (const r of runs().sort((a, b) => dir * (get(a) - get(b)) || b.score - a.score)) { const tr = el("tr", {}, tb); cols.forEach((c, i) => { const td = el("td", { className: c[3] === "score" ? "key" : "" }, tr); if (!i) el("i", { style: `background:${color(r.model)}` }, td); td.append(c[2](r)); }); }
}
function csv() {
  const head = ["model", "effort", "boards", "score", "range_low", "range_high", ...D.levels.map(l => l.toLowerCase().replace(" ", "_")), "moves_found", "perfect_clips", "clips", "no_answer", "output_tokens", "seconds", "cost_usd"];
  const rows = D.runs.flatMap(r => ["2d", "3d", "both"].map(k => { const v = r[k]; return [r.model, r.effort, k, v.score, ...v.range, ...v.levels, v.found, v.perfect, v.clips, v.unanswered, v.tokens, v.seconds, v.cost].join(","); }));
  const a = el("a", { href: URL.createObjectURL(new Blob([[head.join(","), ...rows].join("\n") + "\n"], { type: "text/csv" })), download: "blitz-chess-bench.csv" }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* controls */
function toggle(btn, on) { btn.setAttribute("aria-pressed", on); }
function draw() {
  hideTip(); scatter("cost", "cost", usdTick, "Cost per clip in USD"); scatter("time", "seconds", clock, "Time per clip"); levels(); bars("tokens", "tokens", kilo); bars("price", "cost", usd); table();
  $$("#track button").forEach(b => toggle(b, b.dataset.v === S.track)); $$("#models button").forEach(b => toggle(b, !S.hidden.has(b.dataset.v))); $$("#efforts button").forEach(b => toggle(b, !S.noEffort.has(b.dataset.v)));
  for (const id of ["cost", "time"]) $$(`#${id} .ctl button`).forEach(b => toggle(b, b.dataset.v === "best" ? S.best[id] : S.log[id] === (b.dataset.v === "log")));
  $("#count").textContent = D.models.length - S.hidden.size;
}
function flip(set, v) { set.has(v) ? set.delete(v) : set.add(v); draw(); }
function setup() {
  for (const m of D.models) name[m.id] = m.name;
  for (const [v, t] of [["both", "All boards"], ["2d", "2D"], ["3d", "3D"]]) el("button", { onclick: () => { S.track = v; draw(); } }, $("#track"), t).dataset.v = v;
  for (const id of ORDER) { const b = el("button", { className: "model", style: `--c:${color(id)}`, onclick: () => flip(S.hidden, id) }, $("#models"), name[id]); b.dataset.v = id; el("i", {}, b); }
  for (const e of D.efforts) el("button", { onclick: () => flip(S.noEffort, e) }, $("#efforts"), e).dataset.v = e;
  for (const id of ["cost", "time"]) {
    const c = $(`#${id} .ctl`), b = el("button", { className: "check", onclick: () => { S.best[id] = !S.best[id]; draw(); }, title: "Joins the settings that no cheaper or faster setting beats" }, c); el("i", {}, b); b.append("Best value line"); b.dataset.v = "best"; if (id === "time") b.lastChild.textContent = "Fastest line";
    const g = el("div", { className: "seg", role: "group" }, c); g.setAttribute("aria-label", "Scale"); for (const v of ["linear", "log"]) el("button", { onclick: () => { S.log[id] = v === "log"; draw(); } }, g, v[0].toUpperCase() + v.slice(1)).dataset.v = v;
  }
  $("#reset").onclick = () => { S.hidden.clear(); S.noEffort.clear(); draw(); };
  if (D.pending?.length) { const p = $("#pending"); p.hidden = false; p.textContent = `Still running: ${D.pending.join(", ")} effort. Those results will be added when they finish.`; }
  $("#csv").onclick = csv; $("#n-games").textContent = D.games;
  $("#theme").onclick = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch {} };
  const nav = $("#tabs"); for (const s of $$("section")) { const a = el("a", { href: `#${s.id}`, className: "gap" in s.dataset ? "gap" : "" }, nav, s.dataset.tab); a.dataset.v = s.id; }
  const seen = new Map(), io = new IntersectionObserver(es => { for (const e of es) seen.set(e.target.id, e.isIntersecting ? e.intersectionRect.height : 0); const top = [...seen].sort((a, b) => b[1] - a[1])[0][0]; $$("a", nav).forEach(a => { if (a.dataset.v === top) { if (!a.hasAttribute("aria-current")) { a.setAttribute("aria-current", "true"); nav.scrollTo({ left: a.offsetLeft - nav.offsetLeft - 40, behavior: "auto" }); } } else a.removeAttribute("aria-current"); }); }, { threshold: [0, .1, .25, .5, .75, 1] });
  $$("section").forEach(s => io.observe(s));
  let w = 0; new ResizeObserver(() => { const k = `${innerWidth}x${innerWidth <= 900 ? 0 : innerHeight}`; if (k !== w) { w = k; draw(); } }).observe(document.body);
  document.fonts?.ready.then(draw); draw();
  if (location.hash) $(location.hash)?.scrollIntoView();
}
fetch("data.json").then(r => { if (!r.ok) throw r.status; return r.json(); }).then(d => { D = d; setup(); }).catch(e => { console.error(e); const m = el("p", { className: "sub" }, $("#cost .plot"), "The results did not load. Reload the page, or see them on GitHub."); });
