<script lang="ts">
  // The app's menu in Telegram on a phone (the four dots beside the tabs, ui/Nav): it grows out of that button, just
  // above the bar, and goes back into it. The full app's row first (the one filled control), the places under it; `grid`: every one a tile, the
  // install tile the last. An overlay in the stack, as the pull-down (ui/Menu): a tap outside, Escape and Telegram's
  // Back close it. Glass, as the pull-down is: the page under it stands still while it is open.
  import { flushSync, onMount } from 'svelte';
  import ArrowDownToLine from '@lucide/svelte/icons/arrow-down-to-line';
  import { t } from '../lib/i18n/index.svelte';
  import { close, removeOverlay, type Overlay } from '../lib/state/ui.svelte';
  import { haptic } from '../lib/tg';
  import { calm } from './fold';
  import Badge from './Badge.svelte';
  import KbtuMark from './KbtuMark.svelte';
  import { motion } from './motion';
  import type { Place } from './places';

  let { overlay, anchor, items, install, grid = false }: { overlay: Overlay; anchor: HTMLElement; items: Place[]; install: () => void; grid?: boolean } = $props();

  let layer: HTMLDivElement, panel: HTMLDivElement, room: HTMLElement;
  let gone = false, small = 'scale(0.16)';

  onMount(() => {
    const L = layer.getBoundingClientRect(), a = anchor.getBoundingClientRect(), R = room.getBoundingClientRect();
    if (panel.offsetHeight > R.height) { panel.style.maxHeight = `${R.height}px`; panel.style.overflowY = 'auto'; } // a short phone, large text: it scrolls
    const w = panel.offsetWidth, h = panel.offsetHeight, cx = a.left + a.width / 2, cy = a.top + a.height / 2;
    const y = Math.max(R.top, Math.min(R.bottom - h, cy - h / 2)) - L.top;
    // flush with its button's edge; beside the button where it would cover it (a tablet's side rail)
    const x = cy - L.top > y && cy - L.top < y + h ? a.right - L.left + 8 : cx > L.left + L.width / 2 ? L.width - w - 10 : Math.max(10, Math.min(a.left - L.left, L.width - w - 10));
    panel.style.left = `${x}px`;
    panel.style.top = `${y}px`;
    panel.style.transformOrigin = `${cx - L.left - x}px ${cy - L.top - y}px`;
    panel.style.visibility = '';
    small = `scale(${(a.width / w).toFixed(3)})`; // the button's own size
    if (!calm()) {
      const m = motion();
      panel.animate([{ transform: small }, { transform: 'scale(1)' }], { duration: m.spring, easing: m.easeBounce });
      panel.animate([{ opacity: 0 }, { opacity: 1 }], { duration: m.fast, easing: 'ease-out' });
    }
    panel.querySelector<HTMLElement>('button')?.focus({ preventScroll: true });
  });

  function finish() {
    const f = document.activeElement;
    if ((!f || f === document.body || layer.contains(f)) && anchor.isConnected) anchor.focus({ preventScroll: true });
    removeOverlay(overlay.id);
  }

  function leave() {
    if (gone) return;
    gone = true;
    if (calm()) return finish();
    panel.animate([{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: small }], { duration: motion().base, easing: motion().easeIn, fill: 'forwards' }).onfinish = finish;
  }
  $effect(() => { if (overlay.closing) leave(); });

  function pick(go: () => void, instant = false) {
    if (gone) return;
    haptic.select();
    if (instant) { gone = true; finish(); flushSync(); }
    else { layer.style.zIndex = 'var(--z-sheet)'; close(overlay.id, false); } // fading, it steps under the screen the pick opens (and under that screen's capsule)
    go();
  }
</script>

<div class="layer" bind:this={layer}>
  <div class="catch" onclick={() => close(overlay.id, true)} role="presentation"></div>
  <i class="room" bind:this={room}></i>
  <div class="panel glass glass-calm" class:grid role="menu" tabindex="-1" bind:this={panel} style="visibility:hidden">
    {#if !grid}
      <button class="app" type="button" role="menuitem" onclick={() => pick(install)}>
        <span class="mark" aria-hidden="true"><KbtuMark size={24} /></span>
        <span class="tx"><b>{t('assist.app')}</b><small>{t('assist.appSub')}</small></span>
        <span class="get" aria-hidden="true"><ArrowDownToLine size={18} strokeWidth={2.4} /></span>
      </button>
    {/if}
    <div class="tiles">
      {#each items as it, i (i)}
        <button class="tile" type="button" role="menuitem" onclick={() => pick(it.onselect, it.instant)}>
          <span class="chip"><it.icon size={20} strokeWidth={2} />{#if it.count}<span class="n" aria-hidden="true"><Badge n={it.count} /></span>{/if}</span><span class="lb">{it.label}</span>
        </button>
      {/each}
      {#if grid}
        <button class="tile lit" type="button" role="menuitem" onclick={() => pick(install)}>
          <span class="chip"><ArrowDownToLine size={20} strokeWidth={2.2} /></span><span class="lb">{t('assist.get')}</span>
        </button>
      {/if}
    </div>
  </div>
</div>

<style>
  .layer { position: absolute; inset: 0; z-index: calc(var(--z-sheet) + 6); }
  .catch { position: absolute; inset: 0; }
  .room { position: absolute; top: calc(max(var(--top), var(--head-bottom)) + 8px); bottom: calc(var(--nav-bottom) + var(--nav-h) + 8px); left: 0; width: 0; visibility: hidden; pointer-events: none; }
  .panel { position: absolute; width: min(316px, calc(100% - 20px)); padding: 8px; border-radius: var(--r-xl); display: flex; flex-direction: column; gap: 4px; }
  .panel.grid { width: min(264px, calc(100% - 20px)); }
  .panel:focus { outline: none; }
  /* on glass a piece is a quiet fill, never a second glass; the radius concentric with the panel's */
  .app { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 12px 10px 10px; border-radius: calc(var(--r-xl) - var(--s-2)); background: var(--fill);
    color: var(--text); text-align: left; transition: background-color var(--t-fast); }
  .app:active, .app:focus-visible { background: var(--fill-2); outline: none; transform: none; opacity: 1; }
  .mark { flex: none; width: 44px; height: 44px; border-radius: var(--r-s); display: grid; place-items: center; background: var(--fill-2); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .tx b { font: 600 var(--fs-row)/1.2 var(--font-text); letter-spacing: -0.012em; }
  .tx small { font: 450 var(--fs-cap)/1.25 var(--font-text); color: var(--text-2); text-wrap: pretty; }
  .get { flex: none; width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: var(--text); color: var(--bg); }
  /* one row of up to four; five and six in rows of three, seven as four and three; the last row centred, never ragged (large text makes a name wider than its share: fewer in a row) */
  .tiles { display: flex; flex-wrap: wrap; justify-content: center; }
  .tile { flex: 1 0 0; }
  .tiles:has(> :nth-child(5)) > .tile, .grid .tile { flex: 0 0 33.333%; }
  .panel:not(.grid) > .tiles:has(> :nth-child(7)) > .tile { flex-basis: 25%; }
  .n { position: absolute; top: -4px; right: -8px; }
  .chip { position: relative; }
  .tile { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: max-content; padding: 8px 4px 6px; color: var(--text); } /* a name as wide as its tile still stands 12 px inside the glass */
  .tile:active, .tile:focus-visible { outline: none; transform: none; opacity: 1; }
  .chip { flex: none; width: 44px; height: 44px; border-radius: 50%; display: grid; place-items: center; background: var(--fill);
    transition: transform var(--t-fast) var(--ease-bounce), background-color var(--t-fast); }
  .tile:active .chip { transform: scale(0.9); background: var(--fill-2); }
  .tile:focus-visible .chip { box-shadow: 0 0 0 2px var(--accent); }
  .lit .chip, .lit:active .chip { background: var(--text); color: var(--bg); }
  .lb { font: 500 var(--fs-cap)/1.2 var(--font-text); white-space: nowrap; }
</style>
