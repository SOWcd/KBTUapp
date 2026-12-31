// The Home Screen app's strip is outside the viewport. Match the flat colours at the page's top edge,
// using the same paint and opacity as each full-page layer, including a scrim on its way in or out.
type Layer = 'scrim' | 'page' | 'alert';
const layers = new Map<HTMLElement, Layer>();
let ground = '';
let frame = 0;
let strip = '';
let sampled = '';

export function replaceThemeColor(color: string): void {
  // iOS ignores edits to content after launch. Both media variants must get a fresh tag.
  document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]').forEach((meta) => {
    if (meta.content === color) return;
    const next = meta.cloneNode() as HTMLMetaElement;
    next.content = color;
    meta.replaceWith(next);
  });
}

export function statusGround(color: string): void {
  ground = hex(rgb(color));
  if (layers.size) refreshStatusColor();
  else paint(ground);
}

function paint(color: string, settled = true) {
  if (color !== strip) replaceThemeColor(strip = color);
  if (settled && color !== sampled) sample();
}

/** iOS 26 ignores theme-color: it reads the strip's colour off a fixed box at the top edge, and looks again only when
 *  one comes or goes (WebKit wants it opaque, full width and over 10 px tall). Lend it one for two frames. */
function sample() {
  if (!sampled) document.addEventListener('visibilitychange', () => { if (!document.hidden) sample(); });
  sampled = strip;
  const box = document.createElement('div');
  box.dataset.statusSample = strip;
  box.style.cssText = `position:fixed;top:0;left:0;right:0;height:16px;z-index:2147483647;background:${strip}`;
  document.body.append(box);
  requestAnimationFrame(() => requestAnimationFrame(() => box.remove()));
}

/** The shell's full-page scrims sit at its edge, either alone or in an overlay wrapper.
 * Cards, posters and nested controls keep their own local scrims. */
export function statusScene(root: HTMLElement): { destroy: () => void } | undefined {
  if (!ground) return;
  const scrims = new Map<HTMLElement, () => void>();
  function sync() {
    for (const [el, remove] of scrims) if (!root.contains(el)) { remove(); scrims.delete(el); }
    for (const el of root.querySelectorAll<HTMLElement>(':scope > .scrim, :scope > * > .scrim')) {
      if (!scrims.has(el)) {
        const layer = statusLayer(el);
        if (layer) scrims.set(el, layer.destroy);
      }
    }
  }
  const overlays = new MutationObserver(sync);
  overlays.observe(root, { childList: true });
  sync();
  return { destroy() {
    overlays.disconnect();
    for (const remove of scrims.values()) remove();
  } };
}

export function statusLayer(node: HTMLElement, kind: Layer = 'scrim'): { destroy: () => void } | undefined {
  if (!ground) return; // only enabled by paint() in the iOS Home Screen app
  layers.set(node, kind);
  const changed = new MutationObserver(refreshStatusColor);
  changed.observe(node, { attributes: true, attributeFilter: ['class', 'style', 'hidden', 'data-behind'] });
  node.addEventListener('transitionrun', refreshStatusColor);
  node.addEventListener('animationstart', refreshStatusColor);
  refreshStatusColor();
  return { destroy() {
    changed.disconnect();
    node.removeEventListener('transitionrun', refreshStatusColor);
    node.removeEventListener('animationstart', refreshStatusColor);
    layers.delete(node);
    refreshStatusColor();
  } };
}

export function refreshStatusColor(): void {
  if (ground && !frame) frame = requestAnimationFrame(draw);
}

const moving = (el: HTMLElement) => el.getAnimations().some((a) => a.pending || a.playState === 'running');
function rgb(css: string): number[] {
  if (!css.startsWith('#')) return (css.match(/[\d.]+/g) ?? []).map(Number);
  const hex = css.length === 4 ? css.slice(1).replace(/./g, (c) => c + c) : css.slice(1);
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
}
const hex = (color: number[]) => '#' + color.map((c) => Math.round(c).toString(16).padStart(2, '0')).join('').toUpperCase();

function draw() {
  frame = 0;
  if (!layers.size) { document.documentElement.dataset.statusDebug = `0:${ground}`; paint(ground); return; } // DEBUG
  // mixing: the colour at the top is still a blend in motion (a scrim fading); a solid layer on top settles it at once
  let color = rgb(ground), animating = false, mixing = false;
  // Sheets and pages share a z-index and paint in DOM order. Alerts are above both.
  const stack = [...layers].sort(([a, ak], [b, bk]) =>
    Number(ak === 'alert') - Number(bk === 'alert') || (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  for (const [el, kind] of stack) {
    if (!el.isConnected) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    // A viewer or alert can fade its outer group, and a page can move with its wrapper.
    const parent = el.parentElement;
    const outer = parent && getComputedStyle(parent);
    const inMotion = moving(el) || !!(parent && moving(parent));
    animating ||= inMotion;
    // a door's screen covers the top from the moment it crosses it, whole or not (lib/state/sheets cross)
    const door = el.matches('.door-on') || !!el.querySelector(':scope > .door-on');
    if (el.matches('[data-behind]') || el.querySelector(':scope > [data-behind]')) continue;
    if (kind === 'page' && !door && (inMotion || style.transform !== 'none' || style.translate !== 'none' || (outer && outer.transform !== 'none'))) {
      // During a page's rise or return it may not reach the window's top yet.
      const box = el.getBoundingClientRect();
      if (box.top > 1 || box.bottom <= 0 || box.left > innerWidth / 2 || box.right < innerWidth / 2) continue;
    }
    const groundOverride = kind === 'page' && style.getPropertyValue('--status-ground').trim();
    const channels = rgb(groundOverride || style.backgroundColor);
    if (channels.length < 3) continue;
    const alpha = (channels[3] ?? 1) * Number(style.opacity) * Number(outer?.opacity ?? 1);
    color = color.map((under, i) => under + (channels[i] - under) * alpha);
    if (alpha > 0.99) mixing = false; else if (inMotion) mixing = true;
  }
  paint(hex(color), !mixing);
  document.documentElement.dataset.statusDebug = `${layers.size}:${hex(color)}:${mixing ? 'mix' : 'set'}:${animating ? 'anim' : 'rest'}`; // DEBUG, drop before merge
  if (animating) refreshStatusColor();
}
