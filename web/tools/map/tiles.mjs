// The map's pictures as tiles for MapLibre (lib/mapgl.ts has the frame): the map is a square sheet, 8192 px at its
// finest level, cut in 512 px tiles over five levels (512 px ... 8192 px across), named as web-mercator tiles
// f<floor>/<z>/<x>_<y>.webp under public/map/<cut>/ (the server caches map/ for a year: a new cut gets a new folder).
//   k8, k8d  our map, light and dark (kbtu-N.svg), without its words; details come in with the levels (k7 until
//            Dec 30: the basement as light as the yard level round it, no steps up to the canteen; k6 until
//            Dec 25: floor 2's grand staircase drawn without its columns; k5 until
//            Dec 11: the basement drawn on floor 1's shell; k4 until
//            Dec 9: the owner's map flaws on floors 1, 2, 4 and 5 fixed; k3 until
//            Dec 9: floor 1's missing stairs and lifts drawn; k2 until
//            Nov 27: the map flaws fixed on floors 1 and 2, the DIT wing closed)
// By hand, with a Chromium to draw (Q: WebP quality, the cuts in the app are 0.85; 1 is lossless, four times the size):
//   Q=0.85 PW=<path to playwright-core> CHROME=<chrome binary> node tools/map/tiles.mjs [floor ...]
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { floorFiles } from './build.mjs';

const here = path.dirname(new URL(import.meta.url).pathname), web = path.join(here, '../..');
const OUT = path.join(web, 'public/map');
const Z0 = 6, TOP = 4, T = 512; // the sheet is one tile at zoom Z0; TOP levels finer
export const name = (cut, f, l, c, r) => { const o = 2 ** (Z0 + l - 1); return path.join(OUT, cut, `f${f}`, String(Z0 + l), `${o + c}_${o + r}.webp`); };

/** by level: far off no small things (the classes the SVG marks them with), then all of it; never its words */
export const tier = (l) => `<style>text{display:none}${l < 1 ? '.mid{display:none}' : ''}${l < 2 ? '.fine{display:none}' : ''}</style>`;
const sized = (svg, css) => svg.replace(/<svg ([^>]*)>/, (_, at) => `<svg width="${T * 2 ** TOP}" height="${T * 2 ** TOP}" ${at}>${css}`);

export async function chrome() {
  const { chromium } = createRequire(import.meta.url)(process.env.PW ?? 'playwright-core');
  const b = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const p = await b.newPage();
  await p.goto('about:blank');
  // a tile of a picture: the square (x, y, size) of it drawn into 512 px; lossless WebP, or lossy at q
  await p.evaluate(() => {
    const pics = new Map();
    window.pic = async (id, src) => { const im = new Image(); im.src = src; await im.decode(); pics.set(id, im); };
    window.drop = (id) => pics.delete(id);
    window.cut = async (parts, q, paper) => {
      const c = new OffscreenCanvas(512, 512), g = c.getContext('2d');
      g.fillStyle = paper; g.fillRect(0, 0, 512, 512); g.imageSmoothingQuality = 'high';
      for (const [id, sx, sy, sw, sh, dx, dy, dw, dh] of parts) g.drawImage(pics.get(id), sx, sy, sw, sh, dx, dy, dw, dh);
      const b = await c.convertToBlob({ type: 'image/webp', quality: q });
      return new Promise((done) => { const r = new FileReader(); r.onload = () => done(r.result.split(',')[1]); r.readAsDataURL(b); });
    };
  });
  return { b, p };
}
const save = (file, b64) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, Buffer.from(b64, 'base64')); };

/** the map: each level straight from the vectors */
async function drawn(p, cut, file, q, paper) {
  const read = await floorFiles();
  for (const f of process.argv.length > 2 ? process.argv.slice(2).map(Number) : [0, 1, 2, 3, 4, 5]) {
    const svg = read(file(f));
    for (let l = 0; l <= TOP; l++) {
      await p.evaluate(([id, src]) => window.pic(id, src), ['s', `data:image/svg+xml;base64,${Buffer.from(sized(svg, tier(l))).toString('base64')}`]);
      const n = 2 ** l, size = (T * 2 ** TOP) / n;
      for (let r = 0; r < n; r++) for (let c = 0; c < n; c++)
        save(name(cut, f, l, c, r), await p.evaluate(([parts, q, paper]) => window.cut(parts, q, paper), [[['s', c * size, r * size, size, size, 0, 0, T, T]], q, paper]));
    }
    console.log(cut, 'floor', f);
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const { b, p } = await chrome();
  for (const [cut, dark] of [['k8', ''], ['k8d', '-dark']]) await drawn(p, cut, (f) => `kbtu-${f}${dark}.svg`, +(process.env.Q ?? 1), dark ? '#0A0B10' : '#DCE0EA');
  await b.close();
}
