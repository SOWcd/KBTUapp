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
  else paint(ground, ground);
}

function paint(color: string, end: string) {
  if (color !== strip) replaceThemeColor(strip = color);
  if (end !== sampled) sample(end);
}

/** iOS 26 ignores theme-color: it reads the strip's colour off a fixed box at the top edge, and looks again only when
 *  one comes or goes (WebKit wants it opaque, full width and over 10 px tall, and looks 4 px down). Lend it one for two
 *  frames, in the colour the change under way ends in: iOS then fades the strip along with the page, not after it.
 *  Only its top 8 px are painted: the capsule and the pills begin there (the owner, Jan 2: it cut their tops off). */
function sample(color: string) {
  if (!sampled) document.addEventListener('visibilitychange', () => { if (!document.hidden) sample(sampled); });
  sampled = color;
  const box = document.createElement('div');
  box.dataset.statusSample = color;
  box.style.cssText = `position:fixed;top:0;left:0;right:0;height:16px;clip-path:inset(0 0 8px);z-index:2147483647;background:${color}`;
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

const running = (el: HTMLElement) => el.getAnimations().filter((a) => a.pending || a.playState === 'running');
/** where the motion under way takes this property; `now` when none touches it */
const last = (el: HTMLElement, prop: 'opacity' | 'transform' | 'backgroundColor', now: string) => running(el).reduce((v, a) =>
  String((a.effect as KeyframeEffect | null)?.getKeyframes().at(-1)?.[prop] ?? v), now);
function lands(el: HTMLElement): boolean {
  try { return new DOMMatrix(last(el, 'transform', 'none')).isIdentity; } catch { return false; } // a percentage: on its way out
}
function rgb(css: string): number[] {
  if (!css.startsWith('#')) return (css.match(/[\d.]+/g) ?? []).map(Number);
  const hex = css.length === 4 ? css.slice(1).replace(/./g, (c) => c + c) : css.slice(1);
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
}
const hex = (color: number[]) => '#' + color.map((c) => Math.round(c).toString(16).padStart(2, '0')).join('').toUpperCase();

function draw() {
  frame = 0;
  if (!layers.size) { paint(ground, ground); return; }
  const now = mix(false);
  paint(now.color, now.animating ? mix(true).color : now.color);
  if (now.animating) refreshStatusColor();
}

/** the colour at the page's top edge: in this frame, or (end) once what moves has come to rest */
function mix(end: boolean): { color: string; animating: boolean } {
  let color = rgb(ground), animating = false;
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
    const inMotion = running(el).length > 0 || !!(parent && running(parent).length);
    animating ||= inMotion;
    // a door's screen covers the top from the moment it crosses it, whole or not (lib/state/sheets cross)
    const door = el.matches('.door-on') || !!el.querySelector(':scope > .door-on');
    if (el.matches('[data-behind]') || el.querySelector(':scope > [data-behind]')) continue;
    if (kind === 'page' && !door && (inMotion || style.transform !== 'none' || style.translate !== 'none' || (outer && outer.transform !== 'none'))) {
      // During a page's rise or return it may not reach the window's top yet.
      const box = el.getBoundingClientRect();
      if (end && inMotion) { if (!lands(el) || (parent && !lands(parent))) continue; }
      else if (box.top > 1 || box.bottom <= 0 || box.left > innerWidth / 2 || box.right < innerWidth / 2) continue;
    }
    const groundOverride = kind === 'page' && style.getPropertyValue('--status-ground').trim();
    const channels = rgb(groundOverride || (end ? last(el, 'backgroundColor', style.backgroundColor) : style.backgroundColor));
    if (channels.length < 3) continue;
    // (a door's comes and goes as it crosses the bars, not as its motion starts)
    const seen = (node: HTMLElement, opacity: string) => Number(end ? (door ? 1 : last(node, 'opacity', opacity)) : opacity);
    const alpha = (channels[3] ?? 1) * seen(el, style.opacity) * (parent && outer ? seen(parent, outer.opacity) : 1);
    color = color.map((under, i) => under + (channels[i] - under) * alpha);
  }
  return { color: hex(color), animating };
}
