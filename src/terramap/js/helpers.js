// ── Math & noise helpers ─────────────────────────────────────────────
const lerp  = (a, b, t) => a + (b - a) * t;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const smoothstep = (e0, e1, x) => {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
};

const hash2 = (x, y) => {
  let h = (x * 374761393 + y * 668265263 + 1013904223) & 0x7fffffff;
  h = ((h >> 13) ^ h) * 1274126177;
  return ((h >> 16) ^ h) & 0x7fffffff;
};

const vnoise = (px, py) => {
  const ix = Math.floor(px), iy = Math.floor(py);
  const fx = px - ix, fy = py - iy;
  const ux = fx * fx * (3 - 2 * fx), uy = fy * fy * (3 - 2 * fy);
  const a = hash2(ix, iy)     / 0x7fffffff;
  const b = hash2(ix + 1, iy) / 0x7fffffff;
  const c = hash2(ix, iy + 1) / 0x7fffffff;
  const d = hash2(ix + 1, iy + 1) / 0x7fffffff;
  return lerp(lerp(a, b, ux), lerp(c, d, ux), uy);
};

const fbm = (x, y, oct = 5) => {
  let v = 0, amp = 0.5, freq = 1;
  for (let i = 0; i < oct; i++) {
    v += amp * vnoise(x * freq, y * freq);
    amp *= 0.5; freq *= 2.1;
  }
  return v;
};
