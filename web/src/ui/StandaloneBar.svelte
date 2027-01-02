<script lang="ts">
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import Maximize2 from '@lucide/svelte/icons/maximize-2';
  import Minimize2 from '@lucide/svelte/icons/minimize-2';
  import Search from '@lucide/svelte/icons/search';
  import X from '@lucide/svelte/icons/x';
  import Badge from './Badge.svelte';
  import ChoiceContent from './MenuChoices.svelte';
  import type { MenuItem } from './menu';
  import { t } from '../lib/i18n/index.svelte';
  import { flushSync, tick, untrack, type Component } from 'svelte';
  import { data } from '../lib/state/data.svelte';
  import { gameInvites } from '../lib/state/session.svelte';
  import { topAction, ui } from '../lib/state/ui.svelte';
  import { backButton, haptic, onAndroid, tg } from '../lib/tg';
  import { backOut, cubicIn } from 'svelte/easing';
  import { calm } from './fold';
  import { glass } from './glass';
  import { placeList } from './placeList';
  import { tabSearches, type TabSearch } from './PullSearch.svelte';

  // Solid pills share the capsule's tint; Back uses the same handler as Telegram's BackButton. `theme`: the screen under
  // them has a look of its own (the map's switch, a story), and the pills are that look's, as the capsule is.
  let { back, tint = null, theme, backOnly = false, inert = false, hidden = false }: { back: boolean; tint?: string | null; theme?: 'light' | 'dark'; backOnly?: boolean; inert?: boolean; hidden?: boolean } = $props();

  // Always-mounted tiles expand from four dots into a shelf below the capsule; the pill turns into a closing x.
  let launching = $state(false), handingOff = $state(false), grid = $state<HTMLDivElement>();
  let trigger: HTMLButtonElement;
  let choiceHeight = $state(0);
  function measureChoices(node: HTMLElement) {
    const resize = new ResizeObserver(() => { choiceHeight = node.offsetHeight; });
    choiceHeight = node.offsetHeight;
    resize.observe(node);
    return { destroy: () => resize.disconnect() };
  }
  function pickChoice(item: MenuItem) {
    if (item.disabled) return;
    haptic.select();
    flushSync(() => { launching = false; });
    trigger.focus({ preventScroll: true });
    item.onselect(trigger);
  }
  // The top screen's action replaces the menu, its icon turning in as the dots fade into the pill; a screen's menu of
  // tiles (the map's) is this same shelf with its tiles, a lit one for a switch that is on.
  const act = $derived(topAction());
  const one = $derived(act?.tiles ? null : act);
  const tiles = $derived<{ icon?: Component<any>; label: string; go: (e: MouseEvent) => void; off?: boolean; on?: boolean; count?: number }[]>(act?.tiles
    ? act.tiles.map((x) => ({ icon: x.icon, label: x.label, off: x.disabled, on: x.checked, go: () => { haptic.select(); x.onselect(trigger); } }))
    : placeList().map((x) => ({ ...x, go: () => { handingOff = true; x.go(trigger); } })));
  // the challenges waiting show on the dots too, while the dots are the app's menu
  const waiting = $derived(act ? 0 : gameInvites());
  // whose tiles: another screen's (or the app's again) closes the shelf
  const owner = $derived(act?.tiles ? act : null);
  // the map's chunk on the press (the other three are warmed with the app, App.svelte warmPages)
  const warm = () => void import('../screens/map/CampusMap.svelte').catch(() => {});
  const esc = (e: KeyboardEvent) => {
    if (e.key === 'Escape' || (launching && act?.choices && e.key === 'Tab')) {
      e.preventDefault(); launching = false; trigger.focus({ preventScroll: true });
    } else if (launching && act?.choices && grid) {
      const all = [...grid.querySelectorAll<HTMLElement>('.choices-body button:not(:disabled), .choices-body input:not(:disabled)')];
      const i = all.indexOf(document.activeElement as HTMLElement);
      const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : null;
      if (next !== null && all.length) { e.preventDefault(); all[(next + all.length) % all.length].focus(); }
    }
  };

  $effect(() => { void owner; void one; untrack(() => (launching = false)); });
  const turn = (_: Element, { out = false } = {}) => ({ duration: calm() ? 0 : out ? 140 : 380, delay: out ? 0 : 60, easing: out ? cubicIn : backOut,
    css: (k: number) => `opacity: ${k}; transform: rotate(${(1 - k) * (out ? 30 : -30)}deg) scale(${0.55 + 0.45 * k})` });
  // Telegram on a computer: the whole screen and back, beside the menu (never outside Telegram, nor before its 8.0)
  const canFull = tg.can('8.0');
  function press(e: MouseEvent) {
    if (one) one.run(e);
    else if (launching) launching = false;
    else {
      handingOff = false;
      grid?.querySelector('.clip')?.scrollTo(0, 0);
      flushSync(() => { launching = true; });
      (grid?.querySelector<HTMLElement>('.choices-body [aria-checked="true"]:not(:disabled)') ?? grid?.querySelector<HTMLElement>(act?.choices ? '.choices-body button:not(:disabled)' : 'button:not(:disabled)'))?.focus({ preventScroll: true });
    }
  }

  // Where this bar is, Search is always its field (where it isn't, the phone's mini app, the Afisha's pull-down): the
  // field borrows the tab's PullSearch, or on a tab without one (Profile) is the app's global search, its results under it.
  // An overlay temporarily replaces the field with Back, preserving the search underneath.
  let field = $state(false), active = $state.raw<TabSearch | null>(null), tabAt = $state(ui.tab);
  let input = $state<HTMLInputElement>();
  const shown = $derived(field && !back);
  // Only the shown tab, or a search outside the tabs (App.svelte); Profile's tab has none, never another tab's.
  const mine = () => ui.tab === 'profile' ? null : [...tabSearches].find((s) => s.node?.closest('.tab')?.classList.contains('on') ?? true) ?? null;
  let q = $state('');
  const everywhere: TabSearch = { node: null, get placeholder() { return t('list.search'); }, get value() { return q; }, set value(v) { q = v; } };
  let Everything = $state<typeof import('../screens/afisha/Everything.svelte').default>();
  const events = $derived(data.events.filter((e) => e.status !== 'cancelled'));

  async function search() {
    tabAt = ui.tab;
    const own = mine();
    if (!own) void import('../screens/afisha/Everything.svelte').then((m) => { Everything = m.default; }, () => {});
    flushSync(() => { field = true; active = own ?? everywhere; });
    input?.focus({ preventScroll: true }); // inside the tap, or iOS shows no keyboard
    await tick();
    if (own) active = mine() ?? everywhere;
    active?.node?.closest('.scroll')?.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function shut() {
    if (active) active.value = '';
    active = null;
    field = false;
    input?.blur();
  }

  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') shut();
    else if (e.key === 'Enter') input?.blur();
  }

  $effect(() => { if (field && ui.tab !== tabAt) shut(); }); // another tab: its own search, not this one's words
  $effect(() => {
    if (backOnly) return;
    document.documentElement.toggleAttribute('data-search', shown); // the capsule steps aside (ui/Capsule.svelte)
    return () => document.documentElement.removeAttribute('data-search');
  });
</script>

<!-- the global search's results, once typed: over the page, under the bar and the tabs; a result's sheet puts Back in the field, and they step aside -->
{#if !hidden && shown && active === everywhere && q.trim() && Everything}<div class="found scroll"><Everything {q} {events} /></div>{/if}

<header class={['bar', theme && `theme-${theme}`]} class:handingOff class:choice-menu={!!act?.choices} style:--choices-height={`${choiceHeight}px`} class:full={ui.full} class:split={canFull && !back && !launching} style:--chrome-tint={tint} {inert} {hidden}>
  <!-- Search and Back slide past each other, the word following its icon; the pill can expand into the field. -->
  <div class="glass glass-pill bar-body top-glass side left" class:back class:field={shown} class:tinted={!!tint} class:bar-solid={onAndroid} use:glass={{ bloom: true }}>
    <span class="tone-base" aria-hidden="true"></span>
    <button class="face" type="button" inert={shown} aria-label={back ? t('web.back') : t('web.search')} onclick={() => (back ? backButton.click() : void search())}>
      <span class="ico" aria-hidden="true"><i class="a"><Search size={15} strokeWidth={2.4} /></i><i class="b"><ChevronLeft size={18} strokeWidth={2.4} /></i></span>
      <span class="txt" aria-hidden="true"><i class="a">{t('web.search')}</i><i class="b">{t('web.back')}</i></span>
    </button>
    <label class="fld" inert={!shown}>
      <Search size={15} strokeWidth={2.4} />
      <input bind:this={input} type="search" enterkeyhint="search" autocomplete="off" placeholder={active?.placeholder ?? t('web.search')}
        aria-label={active?.placeholder ?? t('web.search')} value={active?.value ?? ''} oninput={(e) => { if (active) active.value = e.currentTarget.value; }} onkeydown={keys} />
      <button class="x" type="button" aria-label={t('common.close')} onclick={shut}><X size={15} strokeWidth={2.4} /></button>
    </label>
  </div>
  {#if !backOnly}
  {#if launching}<div class="catch" role="presentation" onclick={() => (launching = false)}></div>{/if}
  <div class="glass glass-calm bar-body top-glass shelf" class:open={launching} class:tinted={!!tint} class:bar-solid={onAndroid} style:--rows={Math.ceil(tiles.length / 2)} aria-hidden="true"><span class="tone-base"></span></div>
  <button class="glass glass-pill bar-body top-glass side more" bind:this={trigger} class:open={launching} class:away={shown} class:tinted={!!tint} class:bar-solid={onAndroid} type="button" inert={shown}
    disabled={one?.disabled} aria-label={act?.label ?? t('web.menu')} aria-haspopup={one ? one.haspopup : 'menu'} aria-expanded={one ? undefined : launching}
    onpointerdown={act ? undefined : warm} onclick={press} onkeydown={esc} use:glass={{ bloom: true }}>
    <span class="tone-base" aria-hidden="true"></span><X size={17} strokeWidth={2.4} />
    {#if waiting && !launching}<span class="cnt" aria-hidden="true"><Badge n={waiting} /></span>{/if}
    {#if one}{#key one.icon}<span class="act" aria-hidden="true" in:turn|global out:turn|global={{ out: true }}>
      {#if one.icon}<one.icon size={17} strokeWidth={2.4} />{:else}{one.label}{/if}
    </span>{/key}{/if}
  </button>
  {#if canFull}
  <button class="glass glass-pill bar-body top-glass side expand" class:away={shown} class:tinted={!!tint} type="button" inert={shown} aria-label={t(ui.full ? 'full.exit' : 'reg.full')}
    onclick={() => (ui.full ? tg.exitFullscreen() : tg.fullscreen())} use:glass={{ bloom: true }}>
    <span class="tone-base" aria-hidden="true"></span>{#if ui.full}<Minimize2 size={15} strokeWidth={2.4} />{:else}<Maximize2 size={15} strokeWidth={2.4} />{/if}
  </button>
  {/if}
  <div class="grid" class:open={launching} class:away={shown} class:hid={!!one} role="menu" tabindex="-1" inert={!launching} bind:this={grid} onkeydown={esc} style:--rows={Math.ceil(tiles.length / 2)}>
    {#each tiles as x, i (i)}
      <button class="tile" inert={!!act?.choices} aria-hidden={act?.choices ? true : undefined} class:on={x.on} type="button" role={x.on === undefined ? 'menuitem' : 'menuitemcheckbox'} aria-checked={x.on} disabled={x.off} style:--i={i}
        onclick={(e) => { launching = false; x.go(e); }}>
        <span class="chip">{#if x.icon}<x.icon size={20} strokeWidth={2} />{/if}{#if x.count}<span class="n" aria-hidden="true"><Badge n={x.count} /></span>{/if}</span>
        <span class="lb">{x.label}</span>
      </button>
    {/each}
    <!-- there and measured before the first opening: the glass knows its size, and the words never stand outside it; after the tiles, which are placed by their number -->
    {#if act?.choices}<div class="clip"><div class="choices-body" use:measureChoices><ChoiceContent {...act.choices} onpick={pickChoice} /></div></div>{/if}
  </div>
  {/if}
</header>

<style>
  /* Centre the 34 px pills on the 38 px capsule, with 10 px clearance on each side. */
  .found { position: fixed; inset: 0; z-index: calc(var(--z-nav) - 1); background: var(--bg);
    padding: var(--page-top) var(--gutter) max(var(--bottom), calc(var(--keyboard-h, 0px) + var(--gutter))); }
  .bar[hidden] { display: none; }
  /* a computer: the tabs' own column (AppTabs), clear of the side rail */
  @media (min-width: 800px) { :global(html:not([data-ntabs])) .found { width: min(100% - 224px, 600px); margin-inline: auto; } }
  .bar { position: absolute; inset: max(8px, calc(var(--safe-top) + (var(--tg-head) - 38px) / 2)) 0 auto; height: 38px;
    z-index: calc(var(--z-sheet) + 7); padding-inline: var(--side); display: flex; align-items: center; pointer-events: none;
    --side: 12px; --more: var(--pill); }
  /* full screen: Telegram's Close and menu float in the window's right corner (its Back in the left), 104 px of it */
  .bar.full { --side: max(12px, calc(108px - (100vw - var(--col)) / 2)); }
  .side { position: relative; flex: none; width: var(--pill); height: 34px; border-radius: var(--r-full); background: none; color: var(--text);
    font: 600 var(--fs-sub)/1 var(--font-text); letter-spacing: -0.005em; pointer-events: auto;
    transition: transform var(--t-spring) var(--ease-bounce), opacity 180ms var(--ease), width 460ms var(--ease-spring); }
  /* the menu's shelf is the right pill grown, its body a .bar-body layer like the bars' (base.css) at the tile menu's
     strength; when all of these are clear or solid: base.css .top-glass, with the capsule */
  .side:active { transform: scale(var(--swell)); opacity: 1; transition-duration: var(--t-press), 180ms, 460ms; } /* a glass island under the finger: the tab bar's round buttons' clock */
  .face:active { transform: none; opacity: 1; } /* the left pill's face rides its pill's swell */
  .side :global(svg) { flex: none; }
  .more { position: absolute; right: var(--side); top: 2px; width: var(--more); display: flex; align-items: center; justify-content: center; }
  .expand { position: absolute; right: calc(var(--side) + var(--more) + 8px); top: 2px; width: 34px; display: grid; place-items: center; }
  /* a phone-sized window: the menu's pill gives it the room, and takes it back while a screen or its own shelf is open */
  @media (max-width: 799.98px) {
    .expand { right: calc(var(--side) + var(--pill) - 34px); }
    .split { --more: calc(var(--pill) - 42px); }
    /* one after the other, never two pills in one place: it is gone before the menu's pill has grown over it, and
       comes back once that pill has given the room back (it used to show at once, on top of the pill still wide) */
    .bar:not(.split) > .expand { opacity: 0; visibility: hidden; transition: opacity var(--t-press) var(--ease-in), visibility 0s var(--t-press); }
    .bar.split > .expand:not(.away) { transition: transform var(--t-spring) var(--ease-bounce), opacity 180ms var(--ease) 220ms, visibility 0s 220ms; } /* unseen, it takes no tap from the menu's pill under it */
  }
  .more.away, .expand.away, .grid.away { opacity: 0; transform: translateX(12px) scale(.9); }
  .face::after { content: ''; position: absolute; inset: -5px 0; } /* 34 seen, 44 to the finger, on what takes the tap: the left pill's face, the right pill itself */
  :is(.more, .expand) > .tone-base::after { content: ''; position: absolute; inset: -5px 0; pointer-events: auto; }

  /* The shelf springs 8 px below the bar with 2% overshoot. On closing, glass and tiles travel together;
     the glass fades before it shrinks to the dots, avoiding a dark box around them. */
  .bar { --spring: var(--ease-glass); }
  .catch { position: fixed; inset: 0; pointer-events: auto; }
  .shelf { position: absolute; right: var(--side); top: 2px; width: var(--more); height: 34px; border-radius: var(--r-xl); background: none; opacity: 0; pointer-events: none;
    transition: transform 420ms var(--ease-spring), width 420ms var(--ease-spring), height 420ms var(--ease-spring), opacity 180ms linear; }
  .shelf.open { width: 208px; height: calc(var(--rows) * 80px + 12px); /* two tiles of 94 and their 4, a row 76 + 4, the shelf's 8 round them */ transform: translateY(42px); opacity: 1; pointer-events: auto;
    transition: transform 520ms var(--spring), width 520ms var(--spring), height 520ms var(--spring), opacity 120ms var(--ease); }
  /* a menu of choices: its rows are cut to the glass, a second box moving with it on the same clock; they fan down out
     of the pill as the tiles do, and draw back into it */
  .bar { --choices-w: min(344px, calc(100vw - var(--side) - 12px)); }
  .clip { position: absolute; right: 0; top: -42px; width: var(--more); height: 34px; border-radius: var(--r-xl); overflow: hidden auto; overscroll-behavior: contain; scrollbar-width: none;
    transition: transform 420ms var(--ease-spring), width 420ms var(--ease-spring), height 420ms var(--ease-spring); }
  .open .clip { transform: translateY(42px); transition: transform 520ms var(--spring), width 520ms var(--spring), height 520ms var(--spring); }
  .choice-menu .shelf.open, .open .clip { width: var(--choices-w); }
  .choices-body { position: absolute; right: 0; top: 0; width: var(--choices-w); }
  .choices-body :global(.rise) { opacity: 0; transform: translateY(calc(-12px - var(--i) * 10px)) scale(.94); transform-origin: 100% 0;
    transition: opacity 120ms var(--ease), transform 420ms var(--ease-spring); }
  .open .choices-body :global(.rise:not(:disabled)) { opacity: 1; }
  .open .choices-body :global(.rise:disabled) { opacity: .45; }
  .open .choices-body :global(.rise) { transform: none;
    transition: opacity 240ms var(--ease) calc(50ms + var(--i) * 25ms), transform 560ms var(--spring) calc(var(--i) * 30ms); }
  /* its dots stay in the pill and fade under the x: there are no tiles for them to become */
  .choice-menu .tile { transition: opacity 160ms var(--ease) 160ms; }
  .choice-menu .open .tile { opacity: 0; transform: translate(var(--x), var(--y)) scale(.125); transition: opacity 120ms var(--ease); }
  .choice-menu .shelf.open, .open .clip { height: var(--choices-height); max-height: calc(100vh - var(--safe-top) - var(--tg-head) - var(--safe-bottom) - 68px); max-height: calc(100dvh - var(--safe-top) - var(--tg-head) - var(--safe-bottom) - 68px); }
  /* the pill's face: the dots leave it (they are the tiles, below), an x turns in where they were */
  .more > :global(svg) { opacity: 0; transform: rotate(-90deg) scale(.5); transition: opacity 180ms var(--ease) 80ms, transform 320ms var(--ease) 40ms; }
  .more.open > :global(svg) { opacity: 1; transform: none; transition: opacity 200ms var(--ease) 90ms, transform 460ms var(--spring) 60ms; }
  /* Closed tiles shrink to an eighth: their chips form 5 px dots, 9 px apart, centred in the pill. */
  .grid { position: absolute; top: 44px; right: var(--side); width: 208px; height: calc(var(--rows) * 80px + 12px); outline: none; pointer-events: none;
    transition: transform 200ms var(--ease), opacity 180ms var(--ease); }
  .grid.open { pointer-events: auto; }
  /* the screen's action holds the pill: the dots draw into its middle and fade (the pill's centre in the grid's box) */
  .grid.hid { opacity: 0; transform: scale(.6); transform-origin: calc(208px - var(--more) / 2) -25px;
    transition: transform 220ms var(--ease-in), opacity 140ms var(--ease-in); }
  .act { position: absolute; inset: 0; display: grid; place-items: center; pointer-events: none; }
  /* 94 wide, 4 of it each side kept clear: the longest name (the anthem's, in Kazakh) stands 12 px inside the glass, never at its edge */
  .tile { position: absolute; left: 8px; top: 8px; width: 94px; height: 76px; padding: 8px 4px 0; display: flex; flex-direction: column; align-items: center; gap: 6px;
    color: var(--text); transform-origin: 50% 28px; transform: translate(var(--x), var(--y)) scale(.125);
    --x: calc(148.5px - var(--more) / 2); --y: -65.5px; transition: transform 420ms var(--ease-spring) calc((3 - var(--i)) * 12ms); }
  .tile:nth-child(even) { left: 106px; --x: calc(59.5px - var(--more) / 2); }
  .tile:nth-child(n + 3) { top: 88px; --y: -136.5px; }
  .handingOff :is(.shelf, .tile, .chip) { transition: none; } /* the dots take the map's colours with its look, never a blank pill between */
  /* three tiles (no map here): the third under the middle of the two, its dot too */
  .tile:nth-child(3):last-child { left: 57px; --x: calc(104px - var(--more) / 2); }
  /* a third row (Games beside the map): closed, its tiles hide in the second row's dots, so the pill keeps its four */
  .tile:nth-child(n + 5) { top: 168px; --y: -216.5px; }
  .tile:nth-child(5):last-child { left: 57px; --x: calc(99.5px - var(--more) / 2); }
  .cnt { position: absolute; z-index: 1; top: -5px; right: -5px; pointer-events: none; } /* over the glass's own sheen */
  .n { position: absolute; top: -4px; right: -8px; }
  .open .tile { transform: none; transition: transform 560ms var(--spring) calc(var(--i) * 30ms); }
  .tile:active, .tile:disabled { opacity: 1; }
  .chip { display: flex; align-items: center; justify-content: center; width: 40px; height: 40px; flex: none; border-radius: var(--r-full);
    background: var(--text); transition: background-color 200ms var(--ease) 140ms, transform 200ms var(--ease-bounce); }
  /* On glass a piece is a quiet fill, never a second glass: the disc the capsule's live icon sits in. */
  .open .chip { background: var(--fill); transition-delay: calc(var(--i) * 30ms), 0s; }
  .open .tile:active:not(:disabled) .chip { transform: scale(.9); background: var(--fill-2); }
  .open .tile:focus-visible { outline: none; }
  .open .tile:focus-visible .chip { box-shadow: 0 0 0 2px var(--accent); }
  .chip { position: relative; }
  .chip :global(svg), .lb, .n { opacity: 0; transition: opacity 80ms var(--ease); }
  .chip :global(svg) { transition-duration: 200ms; }
  .open .chip :global(svg), .open .lb, .open .n { opacity: 1; transition: opacity 240ms var(--ease) calc(90ms + var(--i) * 30ms); }
  .open .tile:disabled :global(svg), .open .tile:disabled .lb { opacity: .35; }
  .open .tile.on .chip { background: var(--text); color: var(--bg); } /* a switch that is on: ink, as every picked thing */
  .lb { max-width: 100%; font: 500 var(--fs-cap)/1.2 var(--font-text); letter-spacing: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  .face { display: flex; align-items: center; justify-content: center; gap: 3px; width: var(--pill); height: 100%; padding-inline: 6px;
    color: inherit; font: inherit; letter-spacing: inherit; transition: opacity 160ms var(--ease); }
  .ico, .txt { display: grid; place-items: center; }
  .txt { overflow: hidden; min-width: 0; }
  /* a face coming in: after the old one has begun to go, the word a beat behind its icon, a soft settle */
  .ico > i, .txt > i { grid-area: 1 / 1; font-style: normal; white-space: nowrap;
    transition: opacity 240ms var(--ease) 70ms, transform 480ms var(--ease-spring) 40ms; }
  .ico > i { display: flex; }
  .txt > i { transition-delay: 110ms, 80ms; }
  /* a face not shown waits a few px to its side (Search to the left of Back), the icon a touch small; going there it is quick */
  .ico > .b, .back .ico > .a, .txt > .b, .back .txt > .a { opacity: 0; transition: opacity 130ms var(--ease-in), transform 220ms var(--ease-in); }
  .ico > .b { transform: translateX(5px) scale(.84); }
  .txt > .b { transform: translateX(9px); }
  .back .ico > .a { transform: translateX(-5px) scale(.84); }
  .back .txt > .a { transform: translateX(-9px); }
  .back .ico > .b, .back .txt > .b { opacity: 1; transform: none; transition: opacity 240ms var(--ease) 70ms, transform 480ms var(--ease-spring) 40ms; }
  .back .txt > .b { transition-delay: 110ms, 80ms; }

  /* the search field: the pill itself, stretched across the bar; its face fades where it stands, the field comes up in it */
  .left.field { width: 100%; }
  .left.field:active { transform: none; }
  .field .face { opacity: 0; }
  .fld { position: absolute; inset: 0; display: flex; align-items: center; gap: 6px; padding: 0 2px 0 11px; opacity: 0;
    transition: opacity 140ms var(--ease); }
  .field .fld { opacity: 1; transition: opacity 260ms var(--ease) 120ms; }
  .fld input { flex: 1; min-width: 0; height: 100%; font: 450 var(--fs-row)/1.2 var(--font-text); letter-spacing: -0.012em; color: var(--text); }
  .fld input::placeholder { color: var(--text-3); }
  .fld input::-webkit-search-cancel-button { display: none; }
  .x { position: relative; display: flex; align-items: center; justify-content: center; width: 30px; height: 30px; flex: none; border-radius: var(--r-full); color: var(--text-2); }
  .x::after { content: ''; position: absolute; inset: -7px; } /* a 44 px target */
  @media (prefers-reduced-motion: reduce) {
    .side, .ico > i, .txt > i, .fld, .shelf, .clip, .choices-body :global(.rise), .grid, .tile, .chip, .more > :global(svg), .chip :global(svg), .lb { transition: opacity 120ms linear !important; }
    .ico > i, .txt > i, .more.away, .expand.away, .grid.away, .grid.hid, .choices-body :global(.rise), .more > :global(svg) { transform: none !important; }
  }
  .clip::-webkit-scrollbar { display: none; }
</style>
