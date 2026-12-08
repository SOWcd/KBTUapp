<script lang="ts">
  // The quick launch (Map, Feed, Gallery, News) of the web app and Telegram on a computer (ui.pills): a round glass
  // button at the tab bar's left end, under the thumb (owner, Dec 5: at the top right "people can't reach it"). Its four
  // tiles rest as dots in the button and spring up into a shelf over the bar; the button turns into a closing x.
  import X from '@lucide/svelte/icons/x';
  import MapIcon from '@lucide/svelte/icons/map';
  import Play from '@lucide/svelte/icons/play';
  import Images from '@lucide/svelte/icons/images';
  import Newspaper from '@lucide/svelte/icons/newspaper';
  import { flushSync } from 'svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { data } from '../lib/state/data.svelte';
  import { irisFrom, openMapFrom, sheets } from '../lib/state/sheets';
  import { areaOn } from '../lib/state/session.svelte';
  import { glass } from './glass';

  let open = $state(false), grid = $state<HTMLDivElement>();
  const iris = (page: 'feed' | 'gallery' | 'news') => (e: MouseEvent) => { irisFrom(e); sheets[page](); };
  const tiles = $derived([
    ...(areaOn('map') ? [{ icon: MapIcon, label: t('map.open'), go: openMapFrom, off: false }] : []),
    { icon: Play, label: t('page.feed'), go: iris('feed'), off: !data.events.some((e) => e.status !== 'cancelled') },
    { icon: Images, label: t('gallery.title'), go: iris('gallery') },
    { icon: Newspaper, label: t('page.news'), go: iris('news') },
  ]);
  // the map's chunk on the press (the other three are warmed with the app, App.svelte warmPages)
  const warm = () => void import('../screens/map/CampusMap.svelte').catch(() => {});
  const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') open = false; };
  function press() {
    if (open) { open = false; return; }
    flushSync(() => { open = true; });
    grid?.querySelector<HTMLElement>('button:not(:disabled)')?.focus({ preventScroll: true });
  }
</script>

<div class="launch">
  {#if open}<div class="catch" role="presentation" onclick={() => (open = false)}></div>{/if}
  <div class="glass glass-pill shelf" class:open aria-hidden="true"><span class="tone-base"></span></div>
  <button class="glass glass-pill btn" class:open type="button" aria-label={t('web.menu')} aria-haspopup="menu" aria-expanded={open}
    onpointerdown={warm} onclick={press} onkeydown={esc} use:glass={{ bloom: true }}>
    <span class="tone-base" aria-hidden="true"></span><X size={22} strokeWidth={2.2} />
  </button>
  <div class="grid" class:open role="menu" tabindex="-1" inert={!open} bind:this={grid} onkeydown={esc}>
    {#each tiles as x, i (i)}
      <button class="tile" type="button" role="menuitem" disabled={x.off} style:--i={i} onclick={(e) => { open = false; x.go(e); }}>
        <span class="chip"><x.icon size={20} strokeWidth={2} /></span>
        <span class="lb">{x.label}</span>
      </button>
    {/each}
  </div>
</div>

<style>
  /* --b: the button, the tab bar's own height and its corner twin's (Nav .mapb) */
  .launch { --b: 54px; position: relative; z-index: 1; pointer-events: auto; /* the dock itself lets taps through */ flex: none; width: var(--b); height: var(--b); }
  .btn { position: relative; width: var(--b); height: var(--b); border-radius: var(--r-full); display: grid; place-items: center; color: var(--text);
    background: none; overflow: hidden; touch-action: manipulation; transition: transform 200ms var(--ease); }
  .btn > .tone-base, .shelf > .tone-base { background: var(--glass-bar); }
  .btn:active { transform: scale(var(--swell)); opacity: 1; }
  .btn > :global(svg) { position: relative; opacity: 0; transform: rotate(-90deg) scale(.5); transition: opacity 180ms var(--ease) 80ms, transform 320ms var(--ease) 40ms; }
  .btn.open > :global(svg) { opacity: 1; transform: none; transition: opacity 200ms var(--ease) 90ms, transform 460ms var(--spring) 60ms; }

  /* the shelf is the button grown: it springs 8 px over the bar with a 2% overshoot; closing, the glass fades before it
     shrinks back to the dots, never a dark box round them */
  .launch { --spring: var(--ease-spring); }
  @supports (transition-timing-function: linear(0, 1)) {
    .launch { --spring: linear(0, 0.083 4%, 0.26 8%, 0.503 13%, 0.707 18%, 0.875 24%, 0.967 30%, 1.011 37%, 1.02 45%, 1.011 55%, 1.003 67%, 1 80%, 1); }
  }
  .catch { position: fixed; inset: 0; pointer-events: auto; }
  .shelf { position: absolute; left: 0; bottom: 0; width: var(--b); height: var(--b); border-radius: var(--r-xl); background: none; opacity: 0; pointer-events: none;
    transition: transform 420ms var(--ease-spring), width 420ms var(--ease-spring), height 420ms var(--ease-spring), opacity 180ms linear; }
  .shelf.open { width: 192px; height: 172px; transform: translateY(calc(-1 * var(--b) - 8px)); opacity: 1; pointer-events: auto;
    transition: transform 520ms var(--spring), width 520ms var(--spring), height 520ms var(--spring), opacity 120ms var(--ease); }

  /* Closed, the tiles shrink to an eighth: their chips are 5 px dots, 9 px apart, round the button's middle. The grid
     sits over the button; a chip's middle is at (51 + 90 col, 36 + 80 row) in it, the button's at (b/2, 180 + b/2) */
  .grid { position: absolute; left: 0; bottom: calc(var(--b) + 8px); width: 192px; height: 172px; outline: none; pointer-events: none; }
  .grid.open { pointer-events: auto; }
  .tile { position: absolute; left: 8px; top: 8px; width: 86px; height: 76px; padding-top: 8px; display: flex; flex-direction: column; align-items: center; gap: 6px;
    color: var(--text); transform-origin: 50% 28px; transform: translate(var(--x), var(--y)) scale(.125);
    --x: calc(var(--b) / 2 - 55.5px); --y: calc(var(--b) / 2 + 139.5px); transition: transform 420ms var(--ease-spring) calc((3 - var(--i)) * 12ms); }
  .tile:nth-child(even) { left: 98px; --x: calc(var(--b) / 2 - 136.5px); }
  .tile:nth-child(n + 3) { top: 88px; --y: calc(var(--b) / 2 + 68.5px); }
  /* three tiles (no map here): the third under the middle of the two, its dot too */
  .tile:nth-child(3):last-child { left: 53px; --x: calc(var(--b) / 2 - 96px); }
  .open .tile { transform: none; transition: transform 560ms var(--spring) calc(var(--i) * 30ms); }
  .tile:active, .tile:disabled { opacity: 1; }
  .chip { display: flex; align-items: center; justify-content: center; width: 40px; height: 40px; flex: none; border-radius: var(--r-full);
    background: var(--text); transition: background-color 200ms var(--ease) 140ms, transform 200ms var(--ease-bounce); }
  /* on glass a piece is a quiet fill, never a second glass */
  .open .chip { background: var(--fill); transition-delay: calc(var(--i) * 30ms), 0s; }
  .open .tile:active:not(:disabled) .chip { transform: scale(.9); background: var(--fill-2); }
  .open .tile:focus-visible { outline: none; }
  .open .tile:focus-visible .chip { box-shadow: 0 0 0 2px var(--accent); }
  .chip :global(svg), .lb { opacity: 0; transition: opacity 80ms var(--ease); }
  .chip :global(svg) { transition-duration: 200ms; }
  .open .chip :global(svg), .open .lb { opacity: 1; transition: opacity 240ms var(--ease) calc(90ms + var(--i) * 30ms); }
  .open .tile:disabled :global(svg), .open .tile:disabled .lb { opacity: .35; }
  .lb { max-width: 100%; font: 500 var(--fs-cap)/1.2 var(--font-text); letter-spacing: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  /* a narrow phone: the button a touch smaller, so each tab keeps a finger's width */
  @media (max-width: 359px) { .launch { --b: 48px; } }
  /* a wide window: the dock stands at the top (Nav), the shelf drops below it */
  @media (min-width: 800px) {
    :global(html:not([data-ntabs])) .shelf { bottom: auto; top: 0; }
    :global(html:not([data-ntabs])) .shelf.open { transform: translateY(calc(var(--b) + 8px)); }
    :global(html:not([data-ntabs])) .grid { bottom: auto; top: calc(var(--b) + 8px); }
    :global(html:not([data-ntabs])) .tile { --y: calc(var(--b) / -2 - 48.5px); }
    :global(html:not([data-ntabs])) .tile:nth-child(n + 3) { --y: calc(var(--b) / -2 - 119.5px); }
  }
  @media (prefers-reduced-motion: reduce) {
    .btn, .shelf, .tile, .chip, .btn > :global(svg), .chip :global(svg), .lb { transition: opacity 120ms linear !important; }
    .btn > :global(svg) { transform: none !important; }
  }
</style>
