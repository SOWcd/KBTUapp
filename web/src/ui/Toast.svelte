<script lang="ts">
  // One pill morphs between phrases without replaying its entrance; holding pauses auto-hide, swiping dismisses it.
  import { holdToast, toast } from '../lib/state/ui.svelte';
  import { power } from '../lib/state/power.svelte';
  import Emoji from './Emoji.svelte';
  import Founder from './Founder.svelte';
  import { glass } from './glass';
  import { untrack } from 'svelte';
  import { cubicOut } from 'svelte/easing';
  import { t } from '../lib/i18n/index.svelte';

  const T = { // timings in ms; auto-hide lives in say() (state/ui.svelte.ts)
    pop: 450, grow: 480,          // the glass rises on a spring and grows out of its emoji
    bounceAt: 90, bounce: 540,    // the emoji lands a beat after the glass
    lineAt: 130, line: 300,       // then the line comes into focus
    morph: 420, swapOut: 160, swapAt: 60, swapIn: 280, // one phrase into the next: the width springs, lines cross
    exit: 380,                    // the line folds into the emoji, the circle lifts and pops away: quicker than the entrance
    fling: 280, snap: 420,        // a swipe throws it on with its speed; a short one springs back
    fade: 180,                    // reduced motion and power saving: a plain fade, nothing moves or resizes
    flipAt: 520, flip: 280,       // a toggle toast's switch flips once its line is in
  };
  // a damped spring (8% overshoot, settled at the end); no linear() (iOS < 17.2, old Android WebViews): a close bezier
  const SPRING = CSS.supports?.('animation-timing-function', 'linear(0, 1)')
    ? 'linear(0, .093, .299, .531, .739, .898, 1.003, 1.061, 1.082, 1.08, 1.065, 1.046, 1.028, 1.013, 1.002, .996, .993, .993, .994, .996, .997, .999, 1)'
    : 'cubic-bezier(.32, 1.25, .4, 1)';
  const vars = `--spring:${SPRING};--t-pop:${T.pop}ms;--t-bounce:${T.bounce}ms;--at-bounce:${T.bounceAt}ms;--at-flip:${T.flipAt}ms;--t-flip:${T.flip}ms`;
  // Read once per showing: a sheet closing after say() must not move the toast; the map's bottom holds its place card.
  const atTop = () => { const d = document.documentElement.dataset; return ('sheet' in d || 'map' in d) && !toast.low; };
  const calm = () => power.lite || matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fade = (ms: number) => ({ duration: ms, css: (k: number) => `opacity:${k}` });

  const line = $derived(toast.text.split('\n')[0]), sub = $derived(toast.text.split('\n')[1] ?? '');

  let pill = $state<HTMLElement>();
  let from = [0, 0];
  const at = new WeakMap<Element, [number, number, number]>();
  let top = $state(false);
  let fresh = $state(true); // nothing on screen yet: the entrance, not a morph
  // per phrase only: the pill binding a frame later re-ran this and turned `fresh` off, so the emoji never bounced in
  $effect.pre(() => {
    void toast.id;
    untrack(() => {
      fresh = !pill;
      // a phrase arriving during the exit revives the same pill: tappable again, nothing of a swipe left on it
      if (pill?.classList.contains('going')) { pill.classList.remove('going'); unshift(pill); fling = null; }
      if (fresh) top = atTop();
      from = [pill?.offsetWidth ?? 0, pill?.offsetHeight ?? 0];
      // Capture both positions before either leaves the flow, or the line moves onto the emoji in a theme snapshot.
      for (const c of pill?.children ?? []) { const e = c as HTMLElement; at.set(c, [e.offsetLeft, e.offsetTop, e.offsetWidth]); }
    });
  });
  $effect(() => {
    void toast.id;
    const el = pill;
    if (!el || !from[0] || calm()) return;
    const to = [el.offsetWidth, el.offsetHeight];
    if (Math.abs(to[0] - from[0]) < 2 && Math.abs(to[1] - from[1]) < 2) return;
    // Keep the line at its final width while the pill resizes: wrapping mid-animation makes it grow taller and jump.
    const tx = [...el.querySelectorAll<HTMLElement>('.tx')].find((n) => !n.style.position);
    if (tx) tx.style.flex = `0 0 ${tx.offsetWidth + 1}px`; // a pixel more: offsetWidth rounds, a line that just fitted broke at its soft hyphen
    el.animate({ width: [`${from[0]}px`, `${to[0]}px`], height: [`${from[1]}px`, `${to[1]}px`] }, { duration: T.morph, easing: SPRING }).finished
      .catch(() => {}).finally(() => tx?.style.removeProperty('flex'));
  });

  // Freeze the leaving line's position and width outside the flow so the pill measures only the new one.
  function leave(node: HTMLElement) {
    const [l, t, w] = at.get(node) ?? [node.offsetLeft, node.offsetTop, node.offsetWidth];
    // a pixel more: offsetWidth rounds, and a line that just fitted broke at its soft hyphen as it left
    node.style.cssText += `position:absolute;left:${l}px;top:${t}px;width:${w + 1}px;`;
    if (calm()) return fade(T.fade);
    return { duration: T.swapOut, css: (k: number) => `opacity:${k};filter:blur(${(1 - k) * 4}px)` };
  }
  function come(_node: HTMLElement, { at }: { at: number }) {
    if (calm()) return fade(T.fade);
    return { delay: at, duration: fresh ? T.line : T.swapIn, easing: cubicOut,
      css: (k: number) => `opacity:${k};filter:blur(${(1 - k) * 5}px);transform:translateX(${(1 - k) * 6}px)` };
  }
  function grow(node: HTMLElement) {
    if (calm()) return fade(T.fade);
    const r = node.offsetWidth - node.offsetHeight;
    return { duration: T.grow, easing: cubicOut,
      css: (k: number) => `clip-path:inset(0 ${(1 - k) * r}px 0 0 round 999px);opacity:${Math.min(1, k * 3)}` };
  }
  function shrink(node: HTMLElement) {
    node.classList.add('going');
    if (fling) { // cubicOut starts at 3x, so a third of the duration preserves the finger's speed
      const [x, y, vx, vy] = fling, d = T.fling / 3;
      fling = null;
      return { duration: T.fling, easing: cubicOut, css: (k: number) => { const u = 1 - k;
        return `${offsetProperty}:${offset(x + vx * d * u, y + vy * d * u)};opacity:${k * k};--xo:${k};--eb:${u * 4}px`; } };
    }
    if (calm()) return fade(T.fade);
    const r = node.offsetWidth - node.offsetHeight, h = node.offsetHeight / 2;
    return { duration: T.exit, css: (k: number) => {
      const u = 1 - k, c = Math.min(1, u / 0.6), q = Math.max(0, (u - 0.5) / 0.5);
      const s = c * c * (3 - 2 * c); // smoothstep: the wipe eases in and settles on the circle
      return `clip-path:inset(0 ${s * r}px 0 0 round 999px);opacity:${1 - q * q};transform-origin:${h}px 50%;--xo:${1 - c};--eb:${q * 3}px;`
        + `transform:translate(-50%, ${-q * 6}px) scale(${1 - 0.6 * q * q}) rotate(${q * 14}deg)`;
    } };
  }

  // Swipe sideways or toward the nearest edge; resist the other way. Capture only after movement so taps reach Undo.
  let drag: { id: number; x: number; y: number; dx: number; dy: number; t: number; vx: number; vy: number; on: boolean } | null = null;
  let fling: number[] | null = null; // where the finger let go and its speed (px, px/ms), for the exit
  const free = (dy: number) => (top ? dy <= 0 : dy >= 0);
  const rubber = (d: number) => (d * 40) / (40 + Math.abs(d));
  // the finger's offset: the `translate` property where there is one (Chrome 104+, iOS 14.1+), else composed into transform
  const offsetProperty = CSS.supports?.('translate', '1px') ? 'translate' : 'transform';
  const offset = (x: number, y: number) => offsetProperty === 'translate' ? `${x}px ${y}px` : `translate(calc(-50% + ${x}px), ${y}px)`;
  function unshift(el: HTMLElement) { for (const k of ['translate', 'transform', 'opacity']) el.style.removeProperty(k); }
  // a finger lost (released outside before the capture, the app hidden, the window blurred) never leaves the hold on
  function reset() {
    if (!drag) return;
    if (drag.on && pill) unshift(pill);
    drag = null;
    holdToast(false);
  }
  function down(e: PointerEvent) {
    if (drag || !e.isPrimary || pill?.classList.contains('going')) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, dx: 0, dy: 0, t: e.timeStamp, vx: 0, vy: 0, on: false };
    holdToast(true);
  }
  function move(e: PointerEvent) {
    if (!drag || e.pointerId !== drag.id || !pill) return;
    const dx = e.clientX - drag.x, raw = e.clientY - drag.y, dy = free(raw) ? raw : rubber(raw);
    if (!drag.on) { if (Math.hypot(dx, raw) < 6) return; drag.on = true; pill.setPointerCapture(e.pointerId); }
    const dt = Math.max(1, e.timeStamp - drag.t); // the speed, smoothed over the last few moves
    drag.vx = 0.6 * ((dx - drag.dx) / dt) + 0.4 * drag.vx;
    drag.vy = 0.6 * ((dy - drag.dy) / dt) + 0.4 * drag.vy;
    Object.assign(drag, { dx, dy, t: e.timeStamp });
    pill.style[offsetProperty] = offset(dx, dy);
    pill.style.opacity = `${1 - Math.min(0.5, Math.hypot(dx, free(dy) ? dy : 0) / 240)}`;
  }
  function up(e: PointerEvent) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    holdToast(false);
    if (!d.on || !pill) return;
    const live = e.type === 'pointerup' && e.timeStamp - d.t < 90; // a finger that stopped before letting go threw nothing
    const vx = live ? d.vx : 0, vy = live && free(d.vy) ? d.vy : 0;
    // where a flick would carry it in 150 ms: far enough, it goes
    const px = d.dx + vx * 150, py = free(d.dy) ? d.dy + vy * 150 : 0;
    if (e.type === 'pointerup' && (Math.abs(px) > 90 || Math.abs(py) > 44)) {
      const n = Math.hypot(px, py), v = Math.max(1.2, Math.hypot(vx, vy)); // at least a brisk throw
      fling = [d.dx, d.dy, (px / n) * v, (py / n) * v];
      toast.text = '';
      return;
    }
    const o = pill.style.opacity || '1';
    unshift(pill);
    pill.animate({ [offsetProperty]: [offset(d.dx, d.dy), offset(0, 0)], opacity: [o, '1'] }, { duration: calm() ? T.fade : T.snap, easing: SPRING });
  }
</script>

<svelte:window onpointermove={move} onpointerup={up} onpointercancel={up} onblur={reset} />
<svelte:document onvisibilitychange={() => document.hidden && reset()} />

<!-- the live region stays in the page: screen readers miss one that appears with its words already in it -->
<div class="live" role="status">
{#if toast.text}
  <div class="toast glass glass-pill" class:top role="group" style={vars} use:glass bind:this={pill} in:grow out:shrink
    onpointerdown={down}>
    {#key toast.id}
      <span class="em" in:come|global={{ at: fresh ? T.bounceAt : T.swapAt }} out:leave><span class:bounce={fresh}>{#if toast.emoji.startsWith('seal:')}<Founder size={28} idea={toast.emoji === 'seal:idea'} />{:else}<Emoji name={toast.emoji} size={26} />{/if}</span></span>
      <span class="tx" class:two={!!sub} in:come|global={{ at: fresh ? T.lineAt : T.swapAt }} out:leave>{line}{#if sub}<small class="t-foot">{sub}</small>{/if}</span>
      {#if toast.toggle != null}<span class="sw" class:on={toast.toggle} in:come|global={{ at: fresh ? T.lineAt : T.swapAt }} out:leave></span>{/if}
      {#if toast.undo}{@const undo = toast.undo}<button class="undo" in:come|global={{ at: fresh ? T.lineAt : T.swapAt }} out:leave onclick={() => { toast.text = ''; undo(); }}>{t('fc.undo')}</button>{/if}
    {/key}
  </div>
{/if}
</div>

<style>
  .live { display: contents; } /* no box of its own: the toast places itself */
  /* width: max-content — with left: 50% the shrink-to-fit width stopped at half the screen and short phrases wrapped */
  .toast {
    position: absolute; left: 50%; bottom: calc(var(--safe-bottom) + 82px); z-index: var(--z-toast);
    display: flex; align-items: center; gap: 10px; width: max-content; max-width: calc(100% - 40px); padding: 9px 16px 9px 10px;
    border-radius: var(--r-full); font: 600 14px/1.25 var(--font-text); letter-spacing: -0.01em; overflow: hidden;
    transform: translateX(-50%); touch-action: none; user-select: none; -webkit-user-select: none;
    animation: pop var(--t-pop) var(--spring) backwards; /* backwards: once done, a swipe's translate moves it freely */
  }
  .toast:global(.going) { pointer-events: none; }
  /* The web dock sits lower; exclude .top so bottom stays auto instead of stretching the toast. */
  :global(html[data-web]) .toast:not(.top) { bottom: calc(max(0px, var(--safe-bottom) - 14px) + 82px); }
  /* Blur only the emoji: on glass it flattens the backdrop; on text under the moving clip-path it leaves an iOS seam. */
  .toast:global(.going) .tx, .toast:global(.going) .undo { opacity: var(--xo, 1); }
  .toast:global(.going) .em { filter: blur(var(--eb, 0px)); }
  /* a sheet's footer holds its buttons: there the toast drops from the top, under Telegram's header, like an iOS push */
  .toast.top { bottom: auto; top: calc(var(--safe-top) + max(var(--tg-head), 46px) + 8px); animation-name: drop; }
  :global(html[data-map]) .toast.top { top: calc(max(8px, var(--safe-top) + (var(--tg-head) - 38px) / 2) + 50px); } /* under the map's header row (MapTopRow .side) */
  .em { display: flex; flex: none; }
  /* the one tap a toast takes: Undo, the accent's ink, its own 44 px of height to hit */
  .undo { flex: none; align-self: stretch; margin: -9px -8px -9px 2px; padding: 0 var(--s-2); color: var(--accent); font: inherit; font-weight: 700; }
  /* a long line wraps between words, two lines at most (a name never cut in the middle; a third line ends in …) */
  .tx { min-width: 0; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
  .tx.two { display: block; }
  .tx small { display: block; letter-spacing: 0; }
  /* a toggle toast's switch (power saving), Settings' switch made small: it flips once the line is in, from where it was */
  .sw { flex: none; position: relative; width: 34px; height: 20px; margin-right: -4px; border-radius: var(--r-full); background: var(--line-2);
    animation: sw-off var(--t-flip) var(--ease) var(--at-flip) backwards; }
  .sw::after { content: ''; position: absolute; left: 2px; top: 2px; width: 16px; height: 16px; border-radius: 50%; background: var(--on-accent);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.25); animation: knob-off var(--t-flip) var(--ease) var(--at-flip) backwards; }
  .sw.on { background: var(--switch-on); animation-name: sw-on; }
  .sw.on::after { transform: translateX(14px); background: var(--switch-knob); animation-name: knob-on; }
  @keyframes sw-on { from { background: var(--line-2); } }
  @keyframes sw-off { from { background: var(--switch-on); } }
  @keyframes knob-on { from { transform: none; background: var(--on-accent); } }
  @keyframes knob-off { from { transform: translateX(14px); background: var(--switch-knob); } }
  .bounce { display: flex; animation: bounce var(--t-bounce) cubic-bezier(.3, 1.6, .5, 1) var(--at-bounce) both; }
  @keyframes pop { from { transform: translate(-50%, 14px) scale(0.92); } }
  @keyframes drop { from { transform: translate(-50%, -14px) scale(0.92); } }
  @keyframes bounce { from { transform: scale(0.3) rotate(-18deg); } }
  :global(html.lowfx) .toast, :global(html.lowfx) .bounce { animation: none; }
  @media (prefers-reduced-motion: reduce) { .toast, .bounce, .sw, .sw::after { animation: none; } }
</style>
