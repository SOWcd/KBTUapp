<script lang="ts">
  // Telegram on a phone: Telegram's own controls hold the top corners, so what the web app's side pills have (Search,
  // the places; Back stays Telegram's) lives in one floating button, with the way to the full app on the home screen.
  // It can be dragged anywhere between the capsule and the tab bar, lands on the nearer side and stays there on this
  // phone. A solid disc, never a blur: it floats over scrolling lists. Its own chunk (App.svelte), Telegram only.
  // Three looks for the owner to pick from (?assist=a the tile grid, b the pull-down, c the install card first; in
  // Telegram the start link: startapp=assista). shortcut: a link switch; once he picks, the other two go.
  import { flushSync } from 'svelte';
  import ArrowDownToLine from '@lucide/svelte/icons/arrow-down-to-line';
  import { t } from '../lib/i18n/index.svelte';
  import { lazy } from '../lib/state/openers';
  import { open, overlays } from '../lib/state/ui.svelte';
  import { haptic, onAndroid, tg } from '../lib/tg';
  import { gameInvites } from '../lib/state/session.svelte';
  import AssistPanel from './AssistPanel.svelte';
  import Badge from './Badge.svelte';
  import { calm } from './fold';
  import { menu } from './menu';
  import { motion } from './motion';
  import { places } from './places';

  let { inert = false }: { inert?: boolean } = $props();

  const kept = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
  const keep = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* blocked: this launch only */ } };

  const asked = new URLSearchParams(location.search).get('assist') ?? /^assist([abc])$/.exec(tg.startParam)?.[1];
  if (asked) keep('kb-assist-look', asked);
  const look = asked ?? kept('kb-assist-look') ?? 'c';

  // where it rests: a side, and how far down its rail (0 the top, 1 just above the tab bar)
  const was = /^([lr]):([\d.]+)$/.exec(kept('kb-assist') ?? '');
  let side = $state(was?.[1] ?? 'r'), y = $state(was ? Math.min(1, Number(was[2])) : 1);

  let el: HTMLButtonElement, rail: HTMLDivElement;
  let drag: { x: number; y: number; on: boolean } | null = null, dropped = false;
  function down(e: PointerEvent) {
    dropped = false;
    if (e.button) return;
    drag = { x: e.clientX, y: e.clientY, on: false };
    el.setPointerCapture(e.pointerId); // a mouse's moves leave the disc at once: they stay its own
  }
  function move(e: PointerEvent) {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.on) {
      if (Math.hypot(dx, dy) < 8) return;
      drag.on = true;
      el.classList.add('drag');
    }
    el.style.transform = `translate3d(${dx}px, ${dy}px, 0) scale(1.1)`; // written straight: no reactive state per frame
  }
  function drop() {
    const d = drag;
    drag = null;
    if (!d?.on) return;
    dropped = true; // the click that ends a drag is not a tap
    const from = el.getBoundingClientRect(), R = rail.getBoundingClientRect();
    flushSync(() => {
      side = from.left + from.width / 2 < R.left + R.width / 2 ? 'l' : 'r';
      y = Math.max(0, Math.min(1, (from.top - R.top) / Math.max(1, R.height - from.height)));
    });
    el.classList.remove('drag');
    el.style.transform = '';
    keep('kb-assist', `${side}:${y.toFixed(3)}`);
    haptic.soft();
    if (calm()) return;
    const to = el.getBoundingClientRect(), m = motion();
    el.animate([{ transform: `translate3d(${from.left - to.left}px, ${from.top - to.top}px, 0) scale(1.1)` }, { transform: 'none' }], { duration: m.spring, easing: m.easeSpring });
  }

  // open, it is the panel: the disc draws into it and comes back when it closes
  let panel = $state(0);
  const away = $derived(overlays.some((o) => o.id === panel));
  function tap() {
    if (dropped) { dropped = false; return; }
    // Android: the Google Play app (PlaySheet); an iPhone: the home-screen app's steps
    const install = () => void (onAndroid ? lazy(() => import('../screens/sheets/PlaySheet.svelte'), {}) : lazy(() => import('../screens/sheets/InstallSheet.svelte'), { asked: true }));
    if (look === 'b') menu(el, [...places(el), { label: t('assist.app'), icon: ArrowDownToLine, line: true, onselect: install }]);
    else panel = open(AssistPanel, { anchor: el, items: places(el), install, grid: look === 'a' });
  }
</script>

<div class="rail" bind:this={rail} {inert}>
  <button class="puck" class:left={side === 'l'} class:away style:--y={y} bind:this={el} type="button" aria-label={t('web.menu')} aria-haspopup="menu"
    onpointerdown={down} onpointermove={move} onpointerup={drop} onpointercancel={drop} onclick={tap}>
    <span class="dots" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
    {#if gameInvites()}<span class="cnt" aria-hidden="true"><Badge n={gameInvites()} /></span>{/if}
  </button>
</div>

<style>
  /* its room: under the capsule, above the tab bar and the assistant's button beside it */
  .rail { position: absolute; inset: calc(max(var(--top), var(--head-bottom)) + 8px) 10px calc(var(--bottom) + 6px); z-index: var(--z-nav); pointer-events: none; }
  .puck { position: absolute; right: 0; top: calc((100% - 46px) * var(--y)); width: 46px; height: 46px; border-radius: var(--r-full); display: grid; place-items: center;
    background: var(--glass-solid); color: var(--text); box-shadow: 0 0 0 0.5px var(--line-2), inset 0 0.5px 0 var(--line-2), 0 10px 24px -10px rgba(0, 0, 0, 0.5);
    pointer-events: auto; touch-action: none; -webkit-touch-callout: none; -webkit-user-select: none; user-select: none;
    transition: transform var(--t-fast) var(--ease), opacity var(--t-fast) var(--ease), visibility 0s; }
  .puck.left { right: auto; left: 0; }
  .puck:active { transform: scale(var(--swell)); opacity: 1; }
  .puck:global(.drag) { transition: none; box-shadow: 0 0 0 0.5px var(--line-2), inset 0 0.5px 0 var(--line-2), 0 18px 34px -12px rgba(0, 0, 0, 0.6); }
  .puck::after { content: ''; position: absolute; inset: -4px; } /* 46 seen, 54 to the finger */
  /* the web bar's four dots: the same menu, the same mark */
  .dots { display: grid; grid-template-columns: 5px 5px; gap: 4px; }
  .cnt { position: absolute; top: -2px; right: -2px; pointer-events: none; } /* the chess challenges waiting (its Games tile) */
  .dots i { width: 5px; height: 5px; border-radius: 50%; background: currentColor; }
  /* gone with the tab bar under a sheet, and into its own panel */
  .puck.away, :global(html[data-sheet]) .puck { opacity: 0; transform: scale(0.6); visibility: hidden; pointer-events: none;
    transition: transform var(--t-fast) var(--ease-in), opacity var(--t-fast) var(--ease-in), visibility 0s var(--t-fast); }
  /* (no `transform: none` here: the drag is the transform) */
  @media (prefers-reduced-motion: reduce) { .puck { transition: opacity 120ms linear !important; } }
</style>
