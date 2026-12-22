export const FILES = 'abcdefgh';
export const sq = n => [FILES.indexOf(n[0]), +n[1] - 1];
export const ease = x => { x = Math.min(1, Math.max(0, x)); return x * x * (3 - 2 * x); };
export const lerp = (a, b, k) => a + (b - a) * k;

export function parseFen(fen) {
  const out = {};
  fen.split(' ')[0].split('/').forEach((row, i) => {
    let f = 0;
    for (const c of row) { if (/\d/.test(c)) f += +c; else { out[FILES[f] + (8 - i)] = c; f++; } }
  });
  return out;
}

// Small deterministic random generator so every render of a clip is identical.
export function rng(seed) {
  let s = seed >>> 0;
  return () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
