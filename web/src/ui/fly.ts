import { motion } from './motion';
// The tapped poster grows into the event sheet's header (App Store style). A copy of the header starts on the poster,
// scaled down and clipped to the poster's shape around the cover's focus, and opens up into place on the sheet's own
// curve and time, so the two land together; the real header shows when it lands. Only where motion is welcome (not
// lowfx, not "reduce motion"), only from a poster on screen; otherwise the sheet just rises as before.
// A whole story card (the Afisha's hero: it has .words) opens instead of growing: the copy starts as the card itself, its
// own face over the header's, and closes to the header's height while the face fades to the header under it and the
// card's words ride the closing edge up to where the header's words stand. No picture is ever stretched or swapped.
// Returns stop(): the copy goes at once (the sheet closing mid-flight).
// It measures in the first ResizeObserver call, after the browser's own layout and before the first paint: measuring
// at mount forced a layout of the whole new sheet inside the tap (~30 ms at 4x CPU), done again by the frame anyway.
// One observer on the header and the panel from the start: a second one begun inside that call, on the panel (an
// ancestor, so shallower), can't be served in the same pass, and the browser fired its "ResizeObserver loop completed
// with undelivered notifications" error on every flying open (stats js.sheet.event.other, ~100 a day)
export function fly(from: Element | null | undefined, to: HTMLElement, focus?: [number, number] | null): () => void {
  const panel = to.closest<HTMLElement>('[role=dialog]');
  if (!panel || !from?.isConnected || !Element.prototype.animate || document.documentElement.classList.contains('lowfx')
    || matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {};
  let flight: { stop: () => void; reaim: () => void } | null = null;
  const ro = new ResizeObserver(() => {
    if (flight) return flight.reaim();
    flight = from.isConnected && to.isConnected ? launch(from, to, panel, () => ro.disconnect(), focus) : null;
    if (!flight) ro.disconnect();
  });
  ro.observe(to); ro.observe(panel);
  return () => { ro.disconnect(); flight?.stop(); };
}

// what shows of a picture that stands whole in a larger box (object-fit: contain: a wide poster on a Today card)
function shown(el: Element): DOMRect {
  const r = el.getBoundingClientRect();
  if (!(el instanceof HTMLImageElement) || el.matches('.emoji') || !el.naturalWidth || getComputedStyle(el).objectFit !== 'contain') return r;
  const k = Math.min(r.width / el.naturalWidth, r.height / el.naturalHeight), w = el.naturalWidth * k, h = el.naturalHeight * k;
  return new DOMRect(r.left + (r.width - w) / 2, r.top + (r.height - h) / 2, w, h);
}

function launch(from: Element, to: HTMLElement, panel: HTMLElement, done: () => void, focus?: [number, number] | null) {
  const a = shown(from);
  if (!a.width || a.bottom < 0 || a.top > innerHeight) return null;
  const [fx, fy] = focus ?? [0.5, 0.5];
  const r0 = parseFloat(getComputedStyle(from).borderTopLeftRadius) || 0;
  const r1 = parseFloat(getComputedStyle(to).borderTopLeftRadius) || 0;
  const copy = to.cloneNode(true) as HTMLElement;
  const face = from.querySelector(':scope > .words') ? from.cloneNode(true) as HTMLElement : null;
  let anim: Animation | null = null, ride = 0;
  // a 3D mark tapped (an event with no cover) is one thing the whole way: the header's own mark starts as that one, at
  // its size and in its place (the header's is smaller: it used to halve in the tap's frame). Not in the `card` look, whose mark stands turned
  const mark = !face && from.matches('.emoji') ? to.querySelector(':is(.l-poster, .l-ticket) .poster .emoji') : null;
  let markFrom = '';

  // where the header rests: the sheet's rise has only begun, so take its current lift off
  const aim = () => {
    const style = getComputedStyle(panel), tf = style.transform;
    const lift = (tf === 'none' ? 0 : new DOMMatrix(tf).m42) + (parseFloat(style.translate.split(' ')[1]) || 0); // + a growing sheet's glide (Sheet)
    const b = to.getBoundingClientRect(), W = b.width, H = b.height, top = b.top - lift;
    // the poster's shape inside the header: same aspect, as large as fits, placed by the focus
    const sw = a.width / a.height < W / H ? H * a.width / a.height : W, sh = sw * a.height / a.width;
    const L = (W - sw) * fx, T = (H - sh) * fy, k = a.width / sw;
    const e = mark?.getBoundingClientRect();
    if (e?.width) { // the tapped mark is whole in its box, in the middle of it
      const side = Math.min(sw, sh);
      markFrom = `translate(${L + (sw - side) / 2 - (e.left - b.left)}px, ${T + (sh - side) / 2 - (e.top - b.top)}px) scale(${side / e.width})`;
    }
    Object.assign(copy.style, { left: b.left + 'px', top: top + 'px', width: W + 'px', height: H + 'px' });
    if (face) {
      const k = a.width / W, h = a.height / k; // the card at the header's width
      ride = H - h;
      Object.assign(face.style, { width: W + 'px', height: h + 'px' });
      face.style.setProperty('--hh', h + 'px'); // the card's height comes from its row (List.svelte), which the copy has left
      return [
        { transform: `translate(${a.left - b.left}px, ${a.top - top}px) scale(${k})`, clipPath: `inset(0px 0px ${ride}px 0px round ${r0 / k}px)` },
        { transform: 'translate(0px, 0px) scale(1)', clipPath: `inset(0px 0px 0px 0px round ${r1}px)` },
      ];
    }
    return [
      { transform: `translate(${a.left - b.left - k * L}px, ${a.top - top - k * T}px) scale(${k})`,
        clipPath: `inset(${T}px ${W - sw - L}px ${H - sh - T}px ${L}px round ${r0 / k}px)` },
      { transform: 'translate(0px, 0px) scale(1)', clipPath: `inset(0px 0px 0px 0px round ${r1}px)` },
    ];
  };
  const { slow: ms, easeSpring: ease } = motion();
  Object.assign(copy.style, { position: 'fixed', margin: '0', zIndex: '55', pointerEvents: 'none', transformOrigin: '0 0' });
  copy.setAttribute('aria-hidden', 'true'); copy.inert = true; // its buttons' copies take no tap
  const frames = aim();
  document.body.append(copy);
  // the poster itself leaves the list (back in place under the sheet once it lands); the header lands. [data-fly]:
  // what leaves with it (the deck behind the first card)
  const src = (from.closest('[data-fly]') ?? from) as HTMLElement;
  src.style.visibility = to.style.visibility = 'hidden';
  // the details arrive mid-flight and the sheet grows taller: the observer's next calls aim again, so the copy still
  // lands on the header
  const reaim = () => { if (anim?.effect instanceof KeyframeEffect) anim.effect.setKeyframes(aim()); };
  const stop = () => { done(); anim?.cancel(); copy.remove(); src.style.visibility = to.style.visibility = ''; };
  anim = copy.animate(frames, { duration: ms, easing: ease, fill: 'both' });
  if (markFrom) copy.querySelector('.poster .emoji')?.animate([{ transform: markFrom, transformOrigin: '0 0' }, { transform: 'none', transformOrigin: '0 0' }], { duration: ms, easing: ease, fill: 'backwards' });
  // the header's chips were not on the small poster: they come in on the way
  copy.querySelectorAll(':scope > :not(.poster)').forEach((c) => c.animate([{ opacity: 0 }, { opacity: 0, offset: 0.3 }, { opacity: 1 }], { duration: ms }));
  if (face) {
    copy.style.overflow = 'visible'; // a card taller than the header shows below it until the edge closes (the clip's negative inset)
    Object.assign(face.style, { position: 'absolute', left: '0', top: '0', margin: '0', zIndex: '9' });
    copy.append(face);
    // the face goes late, once its picture has nearly reached the header's own crop of it (no double picture on the way)
    face.animate([{ opacity: 1 }, { opacity: 1, offset: 0.3 }, { opacity: 0, offset: 0.65 }, { opacity: 0 }], { duration: ms, fill: 'both' });
    const slide = (el: Element | null, y: number) => el?.animate([{ transform: 'translateY(0px)' }, { transform: `translateY(${y}px)` }], { duration: ms, easing: ease, fill: 'both' });
    slide(face.querySelector(':scope > .words'), ride);
    slide(face.querySelector(':scope > .art'), ride * fy);
  }
  anim.onfinish = stop;
  return { stop, reaim };
}
