// SOWER's particles (ui/SowerArt.svelte). Seed: a handful thrown across the card, low along its foot and rising to
// its top right corner, as three depths (far dust, the body, a few near grains) which the CSS drifts against each
// other. Orbit: a sphere of grains, evenly spread and leaning, its near and far halves turned against each other.
// Each is three paths of zero-length round-capped strokes, as the orb's (tools/orb-dots.mjs); used as masks.
//   node tools/sower-dots.mjs   ->   src/assets/sower/{far,mid,near,globe-near,globe-far}.svg
import fs from 'node:fs';
let s = 11; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647; // seeded: the same picture every run
const gauss = () => (rnd() + rnd() + rnd() + rnd() - 2) * 0.87; // ~N(0, 0.5)
const W = 400, H = 240;
const ease = (t) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));
const path = (x) => 0.86 - 0.74 * ease((x - 0.3) / 0.75); // the throw: flat, then up to the corner
const layer = (n, spread, stray, w, o) => {
  const d = ['', '', ''];
  for (let i = 0; i < n; i++) {
    const loose = rnd() < stray, x = rnd() * 1.1 - 0.05;
    const y = loose ? rnd() : path(x) + gauss() * spread * (0.6 + x * 0.9); // it opens as it flies
    const k = rnd(), cls = k < 0.06 ? 2 : k < 0.32 ? 1 : 0;
    d[cls] += `M${(x * W).toFixed(1)} ${(y * H).toFixed(1)}h0`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice" fill="none" stroke="#fff" stroke-linecap="round">${d.map((p, i) => `<path stroke-width="${w[i]}" opacity="${o[i]}" d="${p}"/>`).join('')}</svg>`;
};
const out = (name, svg) => fs.writeFileSync(new URL(`../src/assets/sower/${name}.svg`, import.meta.url), svg);
fs.mkdirSync(new URL('../src/assets/sower/', import.meta.url), { recursive: true });
out('far', layer(420, 0.2, 0.3, [0.5, 0.8, 1.2], [0.3, 0.45, 0.6]));
out('mid', layer(240, 0.13, 0.1, [0.8, 1.3, 2], [0.5, 0.75, 1]));
out('near', layer(46, 0.1, 0.05, [1.8, 2.8, 4.2], [0.4, 0.65, 0.95]));
// the sphere: a golden-angle spiral (even, no clumps), leaning 0.5 rad; the grains thin out and shrink towards its edge
const globe = (near) => {
  const d = ['', '', ''], n = 900;
  for (let i = 0; i < n; i++) {
    const y0 = 1 - (2 * (i + 0.5)) / n, r = Math.sqrt(1 - y0 * y0), a = i * 2.39996;
    const x = Math.cos(a) * r, z0 = Math.sin(a) * r, y = y0 * Math.cos(0.5) - z0 * Math.sin(0.5), z = y0 * Math.sin(0.5) + z0 * Math.cos(0.5);
    if (z > 0 !== near) continue;
    const cls = Math.abs(z) > 0.8 ? 2 : Math.abs(z) > 0.4 ? 1 : 0;
    d[cls] += `M${(100 + x * 96).toFixed(1)} ${(100 + y * 96).toFixed(1)}h0`;
  }
  const w = near ? [0.7, 1.2, 1.8] : [0.5, 0.7, 0.9], o = near ? [0.45, 0.8, 1] : [0.25, 0.35, 0.45];
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" fill="none" stroke="#fff" stroke-linecap="round">${d.map((p, i) => `<path stroke-width="${w[i]}" opacity="${o[i]}" d="${p}"/>`).join('')}</svg>`;
};
out('globe-near', globe(true));
out('globe-far', globe(false));
