// The assistant's opening out of its button and its Back (lib/state/sheets.ts irisOpen / irisShut call these through
// `kri`). Its own file in the assistant's chunk: the start chunk carries only the hook. Three looks (lib/variant.ts
// `kri`), each the app's motion language (tokens.css: out of what was tapped on the spring, opacity catches up fast,
// leaving quicker than it came) and each transform and opacity alone: the screen is painted once, nothing is clipped.
//   spark  the button's glyph leaves its glass, rises on an arc to the sphere's place and the sphere springs out of
//          it as the screen comes up under them; Back: the sphere folds into the glyph and it falls home
//   lift   the whole screen grows out of the button as a menu does, and goes back into it
//   veil   nothing travels: the screen comes up and the sphere gathers in its place
// A conversation already on the page has no sphere to fly to: spark opens as lift there.
import { kri, type Iris } from '../../lib/state/sheets';
import { variant } from '../../lib/variant';
import { motion } from '../../ui/motion';
import { bloomOpen, bloomShut } from './bloom';

const FLY = 380, RISE = 'cubic-bezier(.15, .75, .25, 1)', FALL = 'cubic-bezier(.3, .45, .45, 1)', ACROSS = 'cubic-bezier(.45, 0, .35, 1)';
let live: Animation[] = [], spark: HTMLElement | null = null, glyph: SVGElement | null = null, shaped: HTMLElement | null = null;

/** whatever is still playing ends here: Back mid-open, a second opening */
function clear() {
  for (const a of live) a.cancel();
  live = [];
  spark?.remove(); spark = null;
  if (glyph) glyph.style.visibility = '';
  glyph = null;
  if (shaped) shaped.style.borderRadius = shaped.style.transformOrigin = '';
  shaped = null;
}
const play = (el: Element, frames: Keyframe[], opts: KeyframeAnimationOptions) => { const a = el.animate(frames, opts); live.push(a); return a; };
const mark = (el: HTMLElement) => el.querySelector<HTMLElement>('[data-iris-to]');
/** the button takes its glyph back */
const caught = (i: Iris) => i.el?.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.12)', offset: 0.3 }, { transform: 'scale(1)' }], { duration: motion().spring, easing: 'ease-out' });

/** the glyph's double from the button to `to` (back: the other way, falling); the real glyph is out of its glass meanwhile */
function fly(i: Iris, to: DOMRect, back: boolean): Animation {
  const svg = i.el?.querySelector('svg') ?? null, w = document.createElement('div'), d = document.createElement('i');
  const dx = to.left + to.width / 2 - i.x, dy = to.top + to.height / 2 - i.y, grown = Math.max(2, to.width / 60);
  w.className = 'kri-spark';
  w.style.cssText = `left:${i.x - i.r}px;top:${i.y - i.r}px;width:${2 * i.r}px;height:${2 * i.r}px`;
  if (svg) { d.append(svg.cloneNode(true)); svg.style.visibility = 'hidden'; }
  w.append(d);
  document.body.append(w);
  spark = w; glyph = svg;
  const t = { duration: back ? 300 : FLY, delay: back ? 100 : 0, fill: 'both', direction: back ? 'reverse' : 'normal' } as const;
  // an arc: up on one curve, across on another (two properties of one box)
  play(w, [{ translate: '0 0' }, { translate: `${dx}px 0` }], { ...t, easing: ACROSS });
  play(w, [{ transform: 'translateY(0)' }, { transform: `translateY(${dy}px)` }], { ...t, easing: back ? FALL : RISE }); // (reversed: FALL gathers speed gently, RISE the other way would drop like a stone)
  // it turns and swells into the sphere, gone as the sphere takes over
  return play(d, [{ transform: 'scale(1) rotate(0deg)', opacity: 1 }, { transform: `scale(${grown * 0.7}) rotate(70deg)`, opacity: 1, offset: 0.6 }, { transform: `scale(${grown}) rotate(90deg)`, opacity: 0 }],
    { ...t, easing: 'ease-in-out' });
}

function lift(el: HTMLElement, i: Iris, back: boolean): Animation {
  const b = el.getBoundingClientRect(), m = motion();
  // a rounded sheet on its way, square again at rest (the box clips already: nothing new to paint each frame)
  shaped = el;
  el.style.borderRadius = '40px';
  el.style.transformOrigin = `${i.x - b.left}px ${i.y - b.top}px`;
  if (back) {
    const a = play(el, [{ transform: 'scale(1)', opacity: 1 }, { opacity: 0, offset: 0.7 }, { transform: 'scale(0.6)', opacity: 0 }], { duration: m.base + 60, easing: m.easeIn, fill: 'forwards' });
    a.addEventListener('finish', () => caught(i));
    return a;
  }
  play(el, [{ opacity: 0 }, { opacity: 1 }], { duration: m.fast + 40, easing: 'ease-out' });
  const a = play(el, [{ transform: 'scale(0.5)' }, { transform: 'scale(1)' }], { duration: m.spring + 60, easing: m.easeBounce });
  a.addEventListener('finish', () => { if (shaped === el) clear(); });
  return a;
}

kri.open = (el, i) => {
  clear();
  const way = variant('kri'), to = mark(el), m = motion();
  if (way === 'bloom') return bloomOpen(el, i, to);
  if (way === 'lift' || (way === 'spark' && !to)) return lift(el, i, false);
  const up = play(el, [{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: 'ease-out' }); // quick: two pages of words never read through each other
  if (!to) return up;
  if (way === 'veil') {
    play(to, [{ opacity: 0 }, { opacity: 1 }], { duration: 300, easing: 'ease-out' });
    play(to, [{ transform: 'scale(1.5)' }, { transform: 'scale(1)' }], { duration: 560, easing: m.easeSpring });
    return up;
  }
  const w = (fly(i, to.getBoundingClientRect(), false), spark), at = FLY * 0.55;
  play(to, [{ opacity: 0 }, { opacity: 1 }], { duration: 180, delay: at, easing: 'ease-out', fill: 'backwards' });
  play(to, [{ transform: 'scale(0.2)' }, { transform: 'scale(1)' }], { duration: m.spring + 100, delay: at, easing: m.easeBounce, fill: 'backwards' })
    .addEventListener('finish', () => { if (spark === w) clear(); }); // the bar is under the screen by now: its glyph is back in it
  return up;
};

kri.shut = (el, i) => {
  clear();
  const way = variant('kri'), to = mark(el), m = motion();
  if (way === 'bloom') return bloomShut(el, i, to);
  if (way === 'lift' || (way === 'spark' && !to)) return lift(el, i, true);
  if (to) {
    play(to, [{ transform: 'scale(1)', opacity: 1 }, { transform: `scale(${way === 'veil' ? 1.25 : 0.2})`, opacity: 0 }], { duration: 200, easing: m.easeIn, fill: 'forwards' });
    if (way === 'spark') {
      const w = (fly(i, to.getBoundingClientRect(), true), spark);
      // only the double goes here: the screen's own fade holds its end until the sheet is taken away
      live[live.length - 1].addEventListener('finish', () => {
        if (spark !== w) return;
        w?.remove(); spark = null;
        if (glyph) glyph.style.visibility = '';
        glyph = null; caught(i);
      });
      // the screen goes at once, quickly; the rest of the clock is the glyph falling home over the page
      return play(el, [{ opacity: 1 }, { opacity: 0, offset: 0.45 }, { opacity: 0 }], { duration: 400, fill: 'forwards' });
    }
  }
  return play(el, [{ opacity: 1 }, { opacity: 0 }], { duration: 180, easing: m.easeIn, fill: 'forwards' });
};
