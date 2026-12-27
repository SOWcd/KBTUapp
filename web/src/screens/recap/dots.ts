// A word as points: where its ink is, picked evenly and in the same order every time (the recap's live particles and the
// dotted numeral on its picture stand on the same points).
const FONT = "700 200px 'Inter Variable', system-ui, sans-serif";

/** Up to `n` points inside the glyphs of `text`, fitted into w x h and centred; x, y in that box's px. */
export function glyphPoints(text: string, n: number, w = 600, h = 240): Float32Array {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const g = c.getContext('2d', { willReadFrequently: true });
  if (!g || !text) return new Float32Array(0);
  g.font = FONT;
  const k = Math.min((w * 0.96) / Math.max(1, g.measureText(text).width), (h * 0.9) / 150); // 150: the digits' height at 200 px
  g.setTransform(k, 0, 0, k, w / 2, h / 2);
  g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, 0, 8);
  const ink = g.getImageData(0, 0, w, h).data, at: number[] = [];
  for (let y = 1; y < h; y += 3) for (let x = 1; x < w; x += 3) if (ink[(y * w + x) * 4 + 3] > 120) at.push(x, y);
  const all = at.length / 2, out = new Float32Array(Math.min(n, all) * 2);
  // golden-ratio steps through the ink, never Math.random: the same word is the same cloud, and even however much ink
  // there is (a fixed stride drew stripes where it nearly divided the count)
  for (let i = 0; i < out.length / 2; i++) { const j = Math.floor(((i * 0.6180339887) % 1) * all); out[i * 2] = at[j * 2]; out[i * 2 + 1] = at[j * 2 + 1]; }
  return out;
}

/** 0..1, the same for the same i: a point's own jitter, phase and pace */
export const noise = (i: number, salt = 0): number => { const v = Math.sin(i * 12.9898 + salt * 78.233) * 43758.5453; return v - Math.floor(v); };
