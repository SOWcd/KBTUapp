// The recap's picture (1080x1920, lib/recapShare.ts `picture`), one per look, black in both themes as a printed thing is.
// Only what the person saw on their own pages; the app's address is stamped under it at y = 1770 (kept free here).
//   A  the dotted numeral of one fact (the room, if there is one: the hours in it are the story), three more under it
//   B  a ticket of black glass: five facts down its length, cut where a ticket tears
import { rw } from '../../lib/i18n/recap';
import type { Page } from '../../lib/recap';
import { H, W } from '../../lib/recapShare';
import { glyphPoints, noise } from './dots';

type G = CanvasRenderingContext2D;
const font = (weight: number, px: number) => `${weight} ${px}px 'Inter Variable', system-ui, sans-serif`;
const INK = '#ffffff', SOFT = '#ffffffa6', HAIR = '#ffffff29';

/** a page's big thing as it is shown: the order of joining reads as a number plate */
export const big = (p: Page): string => (p.key === 'no' ? '№ ' : '') + p.value;

const wrap = (g: G, text: string, width: number): string[] => {
  const out: string[] = [];
  let line = '';
  for (const word of text.split(' ')) {
    const next = line ? line + ' ' + word : word;
    if (!line || g.measureText(next).width <= width) line = next;
    else { out.push(line); line = word; }
  }
  return [...out, line];
};
/** `text` in at most `max` lines of `width`, of even length (no word left alone on the last), the last cut with an
 *  ellipsis; drawn from (x, y) down, `lead` apart */
function lines(g: G, text: string, x: number, y: number, width: number, lead: number, max = 2): void {
  let out = wrap(g, text, width);
  if (out.length > max) { out.length = max; out[max - 1] = out[max - 1].replace(/[\s.,:;]*\S*$/, '') + '…'; }
  else for (let w = width * 0.94; out.length > 1 && w > width * 0.5; w -= width * 0.06) { // narrower while it takes no more lines
    const t = wrap(g, text, w);
    if (t.length > out.length) break;
    out = t;
  }
  out.forEach((l, k) => g.fillText(l, x, y + k * lead, width));
}

const ground = (g: G) => { g.fillStyle = '#000000'; g.fillRect(0, 0, W, H); };
// the stamp after us is centred and whole
const done = (g: G) => { g.globalAlpha = 1; g.textAlign = 'center'; g.setLineDash([]); };

export function paintA(pages: Page[]): (g: G) => void {
  const hero = pages.find((p) => p.key === 'room') ?? pages[0], rest = pages.filter((p) => p !== hero).slice(0, 3);
  return (g) => {
    ground(g);
    g.fillStyle = INK;
    // dust behind everything, so the black is a space and not a slab
    for (let i = 0; i < 260; i++) {
      g.globalAlpha = 0.08 + 0.2 * noise(i, 3);
      g.beginPath(); g.arc(noise(i, 1) * W, noise(i, 2) * H, 1.2 + 2 * noise(i, 4), 0, 6.2832); g.fill();
    }
    g.globalAlpha = 1;
    g.fillStyle = SOFT; g.font = font(600, 46);
    g.fillText(rw(hero.own ? 'mine' : 'campus'), W / 2, 210);
    // the numeral as the particles stand in the app
    const bw = 900, bh = 400, pts = glyphPoints(big(hero), 6000, bw, bh);
    g.fillStyle = INK;
    for (let i = 0; i < pts.length / 2; i++) {
      g.globalAlpha = 0.45 + 0.55 * noise(i, 5);
      g.beginPath(); g.arc((W - bw) / 2 + pts[i * 2] + (noise(i, 6) - 0.5) * 4, 290 + pts[i * 2 + 1] + (noise(i, 7) - 0.5) * 4, 1.1 + 1.7 * noise(i, 8), 0, 6.2832); g.fill();
    }
    g.globalAlpha = 1;
    g.font = font(500, 44);
    lines(g, hero.line, W / 2, 790, 900, 58);
    rest.forEach((p, k) => {
      const y = 1010 + k * 244;
      g.fillStyle = HAIR; g.fillRect(W / 2 - 300, y - 72, 600, 2);
      g.fillStyle = INK; g.font = font(700, 104); g.fillText(big(p), W / 2, y + 30, 900);
      g.fillStyle = SOFT; g.font = font(400, 36);
      lines(g, p.line, W / 2, y + 92, 900, 46);
    });
    done(g);
  };
}

function round(g: G, x: number, y: number, w: number, h: number, r: number) { // roundRect is missing before iOS 16
  g.beginPath(); g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r);
  g.closePath();
}

export function paintB(pages: Page[]): (g: G) => void {
  const rows = pages.slice(0, 5);
  return (g) => {
    ground(g);
    const x = 70, y = 150, w = W - 140, h = 1540, cut = 345;
    // the ticket's glass: a dark body, the light caught at its top corner, a hair rim
    round(g, x, y, w, h, 68);
    g.fillStyle = '#1b1b1e'; g.fill();
    const light = g.createLinearGradient(x, y, x + w * 0.7, y + h * 0.6);
    light.addColorStop(0, '#ffffff1f'); light.addColorStop(0.5, '#ffffff05'); light.addColorStop(1, '#ffffff00');
    g.fillStyle = light; g.fill();
    g.strokeStyle = HAIR; g.lineWidth = 2; g.stroke();
    // where it tears: two bites and the dotted line between them
    g.fillStyle = '#000000';
    for (const bx of [x, x + w]) { g.beginPath(); g.arc(bx, y + cut, 28, 0, 6.2832); g.fill(); }
    g.strokeStyle = HAIR; g.lineWidth = 3; g.setLineDash([3, 15]); g.lineCap = 'round';
    g.beginPath(); g.moveTo(x + 50, y + cut); g.lineTo(x + w - 50, y + cut); g.stroke();
    g.setLineDash([]);

    g.textAlign = 'left';
    g.fillStyle = INK; g.font = font(700, 68);
    g.fillText(rw(rows[0]?.own ? 'mine' : 'campus'), x + 70, y + 198, w - 140);
    rows.forEach((p, k) => {
      const top = y + cut + 50 + k * 228;
      if (k) { g.fillStyle = HAIR; g.fillRect(x + 70, top - 10, w - 140, 2); }
      // the numeral is polished metal: one light across it, inside its own strokes
      const shine = g.createLinearGradient(x + 70, 0, x + 520, 0);
      shine.addColorStop(0, '#ffffff'); shine.addColorStop(0.55, '#b9b9c0'); shine.addColorStop(1, '#ffffff');
      g.fillStyle = shine; g.font = font(700, 92);
      g.fillText(big(p), x + 70, top + 94, w - 140);
      g.fillStyle = SOFT; g.font = font(400, 34);
      lines(g, p.line, x + 70, top + 148, w - 140, 44);
    });
    done(g);
  };
}
