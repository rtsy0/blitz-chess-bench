import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { sq, ease, lerp, parseFen, rng } from './common.js';

const S = 0.0578880794, TOP = 0.0173926558;           // square size and board height in the CC0 chess set
const pos = n => { const [f, r] = sq(n); return new THREE.Vector3((3.5 - f) * S, TOP, (r - 3.5) * S); };
const NAMES = { k: 'king', q: 'queen', r: 'rook', b: 'bishop', n: 'knight', p: 'pawn' };
const HEIGHT = {};
let renderer, scene, camera, clip, view, protos, actors, plan, hands, W, H, noise;

export async function setup(c, canvas) {
  clip = c; view = c.view; W = c.width; H = c.height;
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(W, H, false); renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = .9;
  scene = new THREE.Scene(); scene.background = new THREE.Color(view.wall ?? '#2b2f36');
  const pm = new THREE.PMREMGenerator(renderer); scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture; scene.environmentIntensity = view.ambient ?? .55;

  const key = new THREE.DirectionalLight(view.lightColor ?? '#fff1dc', view.key ?? 2.2);
  key.position.set(...(view.light ?? [.5, .9, -.3])); key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0004; key.shadow.normalBias = .001;
  Object.assign(key.shadow.camera, { left: -.45, right: .45, top: .45, bottom: -.45, near: .1, far: 2.5 }); key.shadow.radius = 3; scene.add(key);

  const table = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), new THREE.MeshStandardMaterial({ map: wood(view.table ?? '#6b4a2f', c.seed ?? 1), roughness: .62 }));
  table.rotation.x = -Math.PI / 2; table.position.y = -.0005; table.receiveShadow = true; scene.add(table);

  const loader = new GLTFLoader();
  const set = await loader.loadAsync('/assets/chess_set/chess_set.gltf'); protos = {};
  set.scene.traverse(o => { if (o.isMesh) { o.castShadow = o.receiveShadow = true; } });
  for (const [k, n] of Object.entries(NAMES)) for (const col of ['white', 'black']) {
    const o = set.scene.getObjectByName(`piece_${n}_${col}_01`) ?? set.scene.getObjectByName(`piece_${n}_${col}`);
    protos[col === 'white' ? k.toUpperCase() : k] = o; HEIGHT[k] = new THREE.Box3().setFromObject(o).getSize(new THREE.Vector3()).y;
  }
  const board = set.scene.getObjectByName('board'); board.rotation.y = view.boardTurn ?? 0; scene.add(board);

  noise = rng((c.seed ?? 1) * 7919 + 13);
  hands = { w: await makeHand(loader, 'w'), b: await makeHand(loader, 'b') };
  buildPlan();
  camera = new THREE.PerspectiveCamera(view.fov ?? 29, W / H, .05, 10);
}

function wood(hex, seed) {
  const r = rng(seed), c = document.createElement('canvas'); c.width = c.height = 1024; const g = c.getContext('2d');
  g.fillStyle = hex; g.fillRect(0, 0, 1024, 1024);
  for (let i = 0; i < 1500; i++) { g.strokeStyle = r() < .5 ? `rgba(0,0,0,${r() * .09})` : `rgba(255,225,180,${r() * .06})`; g.lineWidth = .5 + r() * 3;
    const y = r() * 1024, a = r() * 14; g.beginPath(); g.moveTo(0, y); for (let x = 0; x <= 1024; x += 64) g.lineTo(x, y + Math.sin(x / 180 + a) * a); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(3, 3); t.anisotropy = 4; return t;
}

// A rigged hand in a pinch grip, with a sleeve. Its origin is moved to the pinch point.
async function makeHand(loader, color) {
  const left = view.leftHanded?.includes(color), g = await loader.loadAsync(`/assets/hands/${left ? 'left' : 'right'}.glb`);
  const root = g.scene, skin = new THREE.MeshStandardMaterial({ color: view.skin?.[color] ?? '#c98f6b', roughness: .55 });
  root.traverse(o => { if (o.isMesh) { o.material = skin; o.castShadow = o.receiveShadow = true; o.frustumCulled = false; } });
  // The file lists all joints side by side, so link each finger into a chain before bending it.
  root.updateMatrixWorld(true);
  const j = n => root.getObjectByName(n), seg = ['metacarpal', 'phalanx-proximal', 'phalanx-intermediate', 'phalanx-distal', 'tip'];
  for (const f of ['thumb', 'index-finger', 'middle-finger', 'ring-finger', 'pinky-finger']) {
    let parent = j('wrist'); for (const k of seg) { const o = j(`${f}-${k}`); if (o) { parent.attach(o); parent = o; } } }
  // Joint axes: -Z runs to the fingertip, +Y is the back of the hand. Turn the whole hand to match.
  root.quaternion.copy(j('wrist').getWorldQuaternion(new THREE.Quaternion()).invert());
  const bend = (n, x, y = 0, z = 0) => { const o = j(n); o.rotateY(y); o.rotateZ(z); o.rotateX(-x); }, m = left ? -1 : 1;
  bend('index-finger-phalanx-proximal', .75, .05 * m); bend('index-finger-phalanx-intermediate', .75); bend('index-finger-phalanx-distal', .35);
  bend('middle-finger-phalanx-proximal', .8); bend('middle-finger-phalanx-intermediate', .8); bend('middle-finger-phalanx-distal', .4);
  bend('ring-finger-phalanx-proximal', 1.05); bend('ring-finger-phalanx-intermediate', 1.2); bend('ring-finger-phalanx-distal', .6);
  bend('pinky-finger-phalanx-proximal', 1.1); bend('pinky-finger-phalanx-intermediate', 1.25); bend('pinky-finger-phalanx-distal', .6);
  bend('thumb-metacarpal', .2, -.15 * m); bend('thumb-phalanx-proximal', .15, -.25 * m); bend('thumb-phalanx-distal', .35);
  root.updateMatrixWorld(true);
  const tip = n => j(n).getWorldPosition(new THREE.Vector3());
  const pinch = tip('index-finger-tip').add(tip('thumb-tip')).multiplyScalar(.5), wrist = tip('wrist');
  root.position.sub(pinch); wrist.sub(pinch);
  const grip = new THREE.Group(); grip.add(root);
  const cloth = new THREE.MeshStandardMaterial({ color: view.sleeve?.[color] ?? '#33415c', roughness: .95 });
  const sleeve = new THREE.Mesh(new THREE.CylinderGeometry(.034, .046, .42, 24), cloth); sleeve.castShadow = sleeve.receiveShadow = true;
  sleeve.rotation.x = Math.PI / 2; sleeve.position.copy(wrist).add(new THREE.Vector3(0, .002, .215)); grip.add(sleeve);
  const tilt = new THREE.Group(); tilt.add(grip); 
  const out = new THREE.Group(); out.add(tilt); tilt.rotation.y = color === 'w' ? Math.PI : 0;       // each player reaches from their own side
  out.grip = grip; scene.add(out); return out;
}

const rest = c => new THREE.Vector3((c === 'w' ? -1 : 1) * .2, .045, (c === 'w' ? -1 : 1) * .42);

// Work out, once, who is where at every moment.
function buildPlan() {
  actors = []; plan = []; const at = {}; const taken = { w: 0, b: 0 };
  const spawn = (p, where) => { const o = protos[p].clone(true); if (p.toLowerCase() === 'n') o.rotation.y += (noise() - .5) * .5; else o.rotation.y = noise() * 6.28;
    const j = where ? new THREE.Vector3((noise() - .5) * .1 * S, 0, (noise() - .5) * .1 * S) : new THREE.Vector3(); scene.add(o);
    const a = { o, p, home: where ? pos(where).add(j) : null, keys: [] }; actors.push(a); return a; };
  for (const [n, p] of Object.entries(parseFen(clip.start_fen))) at[n] = spawn(p, n);
  // Pieces already captured before the clip begins are not shown: the table starts clean.
  for (const e of clip.events) {
    const a = at[e.frm], land = pos(e.to).add(new THREE.Vector3((noise() - .5) * .14 * S, 0, (noise() - .5) * .14 * S));
    const step = { e, a, land, from: null, cap: null, rook: null, promo: null };
    if (e.captured) { const v = at[e.captured]; delete at[e.captured]; const i = taken[e.color]++;
      const side = e.color === 'w' ? -1 : 1; step.cap = v; step.pile = new THREE.Vector3(side * (.285 + .045 * Math.floor(i / 6)), 0, side * (.2 - .05 * (i % 6))); }
    delete at[e.frm]; at[e.to] = a;
    if (e.rook) { step.rook = at[e.rook[0]]; delete at[e.rook[0]]; at[e.rook[1]] = step.rook; step.rookLand = pos(e.rook[1]); }
    if (e.promotion) { const q = spawn(e.color === 'w' ? e.promotion.toUpperCase() : e.promotion, null); q.hiddenUntil = true; step.promo = q; at[e.to] = q; }
    plan.push(step);
  }
}

const mix = (a, b, k, lift = 0) => { const v = a.clone().lerp(b, k); v.y += lift * Math.sin(Math.PI * k); return v; };
const gripOf = (p, base) => base.clone().add(new THREE.Vector3(0, HEIGHT[p.toLowerCase()] * .8, 0));

function pose(t) {
  for (const a of actors) { a.o.visible = !a.hiddenUntil; if (a.home) a.o.position.copy(a.home); a.cur = a.home?.clone(); }
  const hand = { w: rest('w'), b: rest('b') }, reach = clip.reach;
  for (const s of plan) {
    const { e, a } = s; if (t < e.t0 - reach) break;
    const R = rest(e.color), from = a.cur.clone(), grab = gripOf(a.p, from), drop = gripOf(a.p, s.land);
    // Pieces move between t0 and t1. The hand comes in just before and leaves just after.
    if (t < e.t0) { hand[e.color] = mix(R, grab, ease((t - e.t0 + reach) / reach), .05); continue; }
    const u = Math.min(1, (t - e.t0) / (e.t1 - e.t0)), legs = [[grab, drop, a, s.land]]; let last = drop;
    if (s.rook) { const rf = gripOf('r', s.rook.cur), rt = gripOf('r', s.rookLand); legs.push([drop, rf, null], [rf, rt, s.rook, s.rookLand]); last = rt; }
    const i = Math.min(legs.length - 1, Math.floor(u * legs.length)), k = ease(u * legs.length - i);
    legs.forEach(([p, q, act, dest], idx) => {
      if (idx > i) return; const kk = idx < i ? 1 : k, h = mix(p, q, kk, .03);
      if (idx === i) hand[e.color] = h;
      if (act) { act.cur = kk >= 1 ? dest.clone() : h.clone().sub(new THREE.Vector3(0, HEIGHT[act.p.toLowerCase()] * .8, 0)); act.o.position.copy(act.cur); }
    });
    if (s.promo && u >= 1) { a.o.visible = false; s.promo.o.visible = true; s.promo.cur = s.land.clone(); s.promo.o.position.copy(s.land); }
    const out = Math.min(1, Math.max(0, (t - e.t1) / reach));
    if (s.cap) { // The capturing hand nudges the captured piece aside, then carries it off to the table.
      const side = e.color === 'w' ? -1 : 1, nudge = s.cap.cur.clone().add(new THREE.Vector3(side * S * .8 * Math.max(0, u * 2 - 1), .03 * Math.max(0, u * 2 - 1), 0));
      s.cap.o.position.copy(u < 1 ? nudge : mix(nudge, s.pile, ease(out), .03)); if (u >= 1) s.cap.cur = s.pile.clone();
    }
    if (u >= 1) hand[e.color] = s.cap ? (out < .7 ? mix(last, gripOf(s.cap.p, s.pile), ease(out / .7), .04) : mix(gripOf(s.cap.p, s.pile), R, ease((out - .7) / .3))) : mix(last, R, ease(out), .05);
  }
  for (const c of 'wb') { hands[c].position.copy(hand[c]); const far = Math.min(1, hand[c].distanceTo(rest(c)) / .3); hands[c].grip.rotation.x = -lerp(.2, .62, far);   // flat on the table at rest, fingers down over the board
    hands[c].rotation.y = lerp((c === 'w' ? 1 : -1) * .35, 0, far) * (view.leftHanded?.includes(c) ? -1 : 1); }
}

function aim(t) {
  const d = Math.PI / 180, sh = view.shake ?? 0, v = (view.cuts ?? []).reduce((a, c) => t >= c.t ? c : a, view);   // the shot on air at time t
  const wob = (f, p) => Math.sin(t * f + p) * .6 + Math.sin(t * f * 2.3 + p * 1.7) * .4;
  const az = v.az * d + sh * .02 * wob(1.1, .3), el = v.el * d + sh * .012 * wob(.9, 2), r = v.dist ?? 1.12;
  const look = new THREE.Vector3(sh * .008 * wob(1.3, 1), .01, view.lookZ ?? 0);
  // Azimuth 0 is White's chair, 180 is Black's.
  camera.position.set(-Math.sin(az) * Math.cos(el) * r, Math.sin(el) * r, -Math.cos(az) * Math.cos(el) * r).add(look);
  camera.up.set(0, 1, 0); if (v.el > 84) camera.up.set(Math.sin(az), 0, Math.cos(az));
  camera.lookAt(look);
}

export function render(t) { pose(t); aim(t); renderer.render(scene, camera); }

// Share of each piece's outline that is not hidden behind something else, measured by drawing flat colours.
export function visibility(t) {
  pose(t); aim(t);
  const rt = new THREE.WebGLRenderTarget(W, H), buf = new Uint8Array(W * H * 4), flat = {}, black = new THREE.MeshBasicMaterial({ color: 0 });
  const saved = [], live = actors.filter(a => a.o.visible), bg = scene.background, tm = renderer.toneMapping;
  scene.traverse(o => { if (o.isMesh) saved.push([o, o.material]); });
  saved.forEach(([o]) => o.material = black);
  live.forEach((a, i) => { flat[i] = new THREE.MeshBasicMaterial({ color: new THREE.Color().setRGB((i + 1) * 5 / 255, 0, 0, THREE.LinearSRGBColorSpace) }); a.o.traverse(o => { if (o.isMesh) o.material = flat[i]; }); });
  scene.background = null; renderer.toneMapping = THREE.NoToneMapping; renderer.setRenderTarget(rt);
  const count = () => { renderer.clear(); renderer.render(scene, camera); renderer.readRenderTargetPixels(rt, 0, 0, W, H, buf); const n = new Array(live.length).fill(0); for (let i = 0; i < buf.length; i += 4) if (buf[i]) { const k = Math.round(buf[i] / 5) - 1; if (k < n.length) n[k]++; } return n; };
  const seen = count(), out = [];
  const all = saved.map(([o]) => [o, o.visible]); live.forEach((a, i) => { saved.forEach(([o]) => o.visible = false); a.o.traverse(o => o.visible = true); const full = count()[i];
    out.push({ piece: a.p, x: a.o.position.x, z: a.o.position.z, seen: seen[i], full }); });
  all.forEach(([o, v]) => o.visible = v); saved.forEach(([o, m]) => o.material = m);
  scene.background = bg; renderer.toneMapping = tm; renderer.setRenderTarget(null); rt.dispose(); return out;
}
