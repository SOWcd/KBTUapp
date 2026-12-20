<script lang="ts">
  // The iOS pull-down (open it with menu() from ui/menu.ts, never directly): anchored at a row's value or a ⋯ button,
  // under it, or above it when there is no room below (a bottom row at 320 px); it grows out of the anchor. Items: a
  // check on the current choice, an icon at the end, destructive ones last in red after a line. A tap outside, Escape
  // and Telegram's Back close it (an overlay in the stack); focus goes to the current choice and back to the anchor.
  // The glass look without the tilt light (use:glass is a measured cost on a surface this short-lived). Tiles: the app's
  // own menu, the top bar's shelf (ui/StandaloneBar) in its body and size, wherever it opens.
  import { calm } from './fold';
  import { motion } from './motion';
  import { onMount, flushSync, untrack } from 'svelte';
  import Check from '@lucide/svelte/icons/check';
  import { close, removeOverlay, type Overlay } from '../lib/state/ui.svelte';
  import { haptic, onAndroid } from '../lib/tg';
  import type { MenuItem } from './menu';

  let { overlay, anchor, items, align, look, avoid = [] }: { overlay: Overlay; anchor: Element; items: MenuItem[]; align?: 'start' | 'end'; look?: 'tiles'; avoid?: Element[] } = $props();
  const tiles = $derived(look === 'tiles');
  // a menu takes its anchor's own theme (the map's, a dark picture's), not the page's
  const scope = untrack(() => anchor.closest('.theme-light, .theme-dark')?.classList.contains('theme-light') ? 'theme-light' : anchor.closest('.theme-dark') ? 'theme-dark' : '');

  const actions = $derived(items.filter((i) => !i.destructive));
  const red = $derived(items.filter((i) => i.destructive));
  const picks = $derived(!tiles && items.some((i) => i.checked !== undefined)); // a column for the check, so the labels line up

  let layer: HTMLDivElement, panel: HTMLDivElement, room: HTMLElement;
  let gone = false;

  onMount(() => {
    const L = layer.getBoundingClientRect(), R = room.getBoundingClientRect();
    // the anchor, or the whole of what holds it among `avoid` (a comment's row around its ⋯): it opens beside all of it
    const a = untrack(() => avoid).filter((el) => el.contains(anchor)).map((el) => el.getBoundingClientRect())
      .reduce((u, r) => DOMRect.fromRect({ x: Math.min(u.left, r.left), y: Math.min(u.top, r.top),
        width: Math.max(u.right, r.right) - Math.min(u.left, r.left), height: Math.max(u.bottom, r.bottom) - Math.min(u.top, r.top) }), anchor.getBoundingClientRect());
    // the room it may take: under Telegram's header row, above the home indicator, and within what the keyboard leaves
    const vv = window.visualViewport;
    const top = Math.max(R.top, vv ? vv.offsetTop : -Infinity), bottom = Math.min(R.bottom, vv ? vv.offsetTop + vv.height : Infinity);
    const w = panel.offsetWidth, h = panel.offsetHeight, gap = 6, edge = 10;
    const end = align ? align === 'end' : a.left + a.width / 2 > L.left + L.width / 2;
    const x = Math.max(edge, Math.min(L.width - w - edge, (end ? a.right - w : a.left) - L.left));
    const below = bottom - a.bottom - gap - edge, above = a.top - top - gap - edge;
    // what it would cover of `avoid` on each side (the area, in px²): a side that covers nothing wins, else the lesser
    const sees = untrack(() => avoid).map((el) => el.getBoundingClientRect());
    const cover = (t: number, b: number) => sees.reduce((sum, r) => sum + Math.max(0, Math.min(b, r.bottom) - Math.max(t, r.top))
      * Math.max(0, Math.min(L.left + x + w, r.right) - Math.max(L.left + x, r.left)), 0);
    const atDown = cover(a.bottom + gap, a.bottom + gap + Math.max(88, Math.min(h, below)));
    const atUp = cover(a.top - gap - Math.max(88, Math.min(h, above)), a.top - gap);
    const down = atDown === atUp ? h <= below || below >= above // nothing to keep in sight: under it, unless above has more room
      : above < 88 ? true : below < 88 ? false : atDown < atUp;
    const fit = Math.max(88, Math.min(h, down ? below : above));
    panel.style.left = `${x}px`;
    panel.style.top = `${down ? a.bottom - L.top + gap : a.top - L.top - gap - fit}px`;
    if (fit < h) panel.style.maxHeight = `${fit}px`;
    panel.style.transformOrigin = `${Math.max(0, Math.min(w, a.left + a.width / 2 - L.left - x))}px ${down ? 0 : fit}px`;
    panel.style.visibility = '';
    if (!calm()) {
      // the app's motion language starts here (tokens.css): it grows out of the anchor on the spring, opacity catches up fast
      const m = motion();
      panel.animate([{ transform: 'scale(0.4)' }, { transform: 'scale(1)' }], { duration: m.spring, easing: m.easeBounce });
      panel.animate([{ opacity: 0 }, { opacity: 1 }], { duration: m.fast, easing: 'ease-out' });
    }
    (panel.querySelector<HTMLElement>('[aria-checked="true"]:not(:disabled)') ?? panel.querySelector<HTMLElement>('button:not(:disabled)'))?.focus({ preventScroll: true });
  });

  // back to the anchor, unless something else took the focus meanwhile (a sheet the pick opened)
  function refocus() {
    const f = document.activeElement;
    const to = anchor.closest<HTMLElement>('button, a, [tabindex]'); // a row's value span: its row
    if ((!f || f === document.body || layer.contains(f)) && to?.isConnected) to.focus({ preventScroll: true });
  }
  function leave() {
    if (gone) return;
    gone = true;
    const done = () => { refocus(); removeOverlay(overlay.id); };
    if (calm()) return done();
    panel.animate([{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(0.92)' }], { duration: motion().fast, easing: motion().easeIn, fill: 'forwards' }).onfinish = done;
  }
  $effect(() => { if (overlay.closing) leave(); });

  function pick(it: MenuItem) {
    if (it.disabled || gone) return;
    haptic.select();
    if (it.instant) { gone = true; refocus(); removeOverlay(overlay.id); flushSync(); }
    else close(overlay.id, false);
    it.onselect(anchor);
  }

  function key(e: KeyboardEvent) {
    const all = [...panel.querySelectorAll<HTMLElement>('button:not(:disabled)')];
    const i = all.indexOf(document.activeElement as HTMLElement);
    const go = (j: number) => { e.preventDefault(); all[(j + all.length) % all.length]?.focus(); };
    if (e.key === 'ArrowDown') go(i + 1);
    else if (e.key === 'ArrowUp') go(i - 1);
    else if (e.key === 'Home') go(0);
    else if (e.key === 'End') go(all.length - 1);
    else if (e.key === 'Tab') { e.preventDefault(); close(overlay.id, true); }
  }
</script>

<div class="layer {scope}" bind:this={layer}>
  <div class="catch" onclick={() => close(overlay.id, true)} role="presentation"></div><!-- the outside tap stops here: it never reaches what's under -->
  <i class="room" bind:this={room}></i>
  <div class="menu glass" class:tiles class:glass-pill={tiles} class:bar-body={tiles} class:bar-solid={tiles && onAndroid} role="menu" tabindex="-1" bind:this={panel} style="visibility:hidden" onkeydown={key}>
    {#if tiles}<span class="tone-base" aria-hidden="true"></span>{/if}
    {#each [actions, red] as group, g (g)}
      {#if !tiles && g && group.length && actions.length}<div class="sep" role="separator"></div>{/if}
      {#each group as it, i (i)}{#if !tiles && it.line && i}<div class="sep" role="separator"></div>{/if}<!-- by place: two items may share a label (a club's roles named alike), and a duplicate key threw and froze the app (owner, Nov 24) -->
        <button class={tiles ? 'tile' : 'it'} class:red={it.destructive} class:picks class:on={tiles && it.checked} role={it.checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={it.checked}
          disabled={it.disabled} onclick={() => pick(it)}>
          {#if picks}<span class="ck">{#if it.checked}<Check size={18} strokeWidth={2.4} />{/if}</span>{/if}
          <span class="lb">{it.label}</span>
          {#if it.icon}{@const Icon = it.icon}<span class={tiles ? 'chip' : 'ic'}><Icon size={20} strokeWidth={2} /></span>{/if}
        </button>
      {/each}
    {/each}
  </div>
</div>

<style>
  .layer { position: absolute; inset: 0; z-index: calc(var(--z-sheet) + 6); } /* over a sheet and the capsule above it */
  .catch { position: absolute; inset: 0; }
  .room { position: absolute; top: max(var(--top), var(--head-bottom)); bottom: var(--safe-bottom); left: 0; width: 0; visibility: hidden; pointer-events: none; }
  .menu { position: absolute; min-width: 220px; max-width: min(290px, calc(100% - 20px)); padding: 6px; border-radius: var(--r-l);
    overflow-y: auto; overscroll-behavior: contain; scrollbar-width: none; }
  .menu:focus { outline: none; }
  .it { position: relative; display: flex; align-items: center; gap: 10px; width: 100%; min-height: var(--ctl-m); padding: 10px 12px; border-radius: calc(var(--r-l) - var(--s-1) * 1.5); /* concentric: the menu's radius less its 6 px of padding */
    font: 450 var(--fs-row)/1.25 var(--font-text); letter-spacing: -0.012em; color: var(--text); text-align: left; transition: background-color var(--t-fast); }
  .it.picks { padding-left: 8px; }
  .it:active:not(:disabled), .it:focus-visible { background: var(--fill); outline: none; transform: none; opacity: 1; }
  @media (hover: hover) { .it:hover:not(:disabled) { background: var(--fill); } }
  .it:disabled { color: var(--text-3); cursor: default; }
  .red { color: var(--danger-text); }
  .ck { flex: none; display: inline-flex; width: 20px; }
  .lb { flex: 1; min-width: 0; overflow-wrap: break-word; hyphens: auto; }
  .ic { flex: none; display: inline-flex; }
  .sep { height: 0.5px; margin: 6px 12px; background: var(--separator); }
  /* tiles: the app's own menu (ui/StandaloneBar's shelf), its sizes: a round quiet disc with the icon, its name under it */
  .menu.tiles { min-width: 0; padding: var(--s-2); border-radius: var(--r-xl); display: grid; grid-template-columns: repeat(2, 86px); gap: var(--s-1); }
  .tiles > .tile:nth-child(4):last-child { grid-column: 1 / -1; justify-self: center; } /* three: the third under the middle, as the shelf's (after the body's span) */
  .tile { width: 86px; height: 76px; padding-top: var(--s-2); display: flex; flex-direction: column-reverse; justify-content: flex-end; align-items: center; gap: 6px; border-radius: var(--r-l);
    color: var(--text); }
  .tile:active, .tile:disabled { opacity: 1; transform: none; }
  .tile:focus-visible { outline: none; }
  .tile:disabled { color: var(--text-3); cursor: default; }
  .chip { flex: none; display: flex; align-items: center; justify-content: center; width: 40px; height: 40px; border-radius: var(--r-full); background: var(--fill);
    transition: background-color var(--t-fast), transform var(--t-fast) var(--ease-bounce); }
  .tile:active:not(:disabled) .chip { transform: scale(.9); background: var(--fill-2); }
  .tile:focus-visible .chip { box-shadow: 0 0 0 2px var(--accent); }
  .tile.on .chip { background: var(--text); color: var(--bg); } /* a switch that is on: ink, as every picked thing */
  .tile .lb { flex: none; max-width: 100%; font: 500 var(--fs-cap)/1.2 var(--font-text); letter-spacing: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
</style>
