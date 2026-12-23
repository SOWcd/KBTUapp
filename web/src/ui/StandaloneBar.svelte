<script lang="ts">
  import ChevronLeft from '@lucide/svelte/icons/chevron-left';
  import Search from '@lucide/svelte/icons/search';
  import X from '@lucide/svelte/icons/x';
  import { t } from '../lib/i18n/index.svelte';
  import { flushSync, tick } from 'svelte';
  import { data } from '../lib/state/data.svelte';
  import { finder, topAction, ui } from '../lib/state/ui.svelte';
  import { backButton, onAndroid } from '../lib/tg';
  import { backOut, cubicIn } from 'svelte/easing';
  import { calm } from './fold';
  import { glass } from './glass';
  import { activeMenu, menu, warmMenu } from './menu';
  import { places } from './places';
  import { tabSearches, type TabSearch } from './PullSearch.svelte';

  // Solid pills share the capsule's tint; Back uses the same handler as Telegram's BackButton. `theme`: the screen under
  // them has a look of its own (the map's switch), and the pills are that look's.
  let { back, tint = null, theme, backOnly = false }: { back: boolean; tint?: string | null; theme?: 'light' | 'dark'; backOnly?: boolean } = $props();

  let trigger = $state<HTMLButtonElement>();
  const act = $derived(topAction());
  const currentMenu = $derived(activeMenu());
  function warm() {
    if (!act || act.haspopup) warmMenu();
    if (!act) void import('../screens/map/CampusMap.svelte').catch(() => {});
  }
  const turn = (_: Element, { out = false } = {}) => ({ duration: calm() ? 0 : out ? 140 : 380, delay: out ? 0 : 60, easing: out ? cubicIn : backOut,
    css: (k: number) => `opacity: ${k}; transform: rotate(${(1 - k) * (out ? 30 : -30)}deg) scale(${0.55 + 0.45 * k})` });
  function press(e: MouseEvent) {
    if (act) act.run(e);
    else menu(e.currentTarget as HTMLElement, places(e.currentTarget as HTMLElement, false), 'end');
  }

  // Where this bar is, Search is always its field (where it isn't, the phone's mini app, places.ts opens the sheet): the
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

  $effect(() => { finder.open = () => void search(); return () => { finder.open = null; }; });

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
    document.documentElement.toggleAttribute('data-search', shown); // the capsule steps aside (ui/Capsule.svelte)
    return () => document.documentElement.removeAttribute('data-search');
  });
</script>

<!-- the global search's results, once typed: over the page, under the bar and the tabs; a result's sheet puts Back in the field, and they step aside -->
{#if shown && active === everywhere && q.trim() && Everything}<div class="found scroll"><Everything {q} {events} /></div>{/if}

<header class={['bar', theme && `theme-${theme}`]} style:--chrome-tint={tint}>
  <!-- Search and Back slide past each other, the word following its icon; the pill can expand into the field. -->
  <div class="glass glass-pill bar-body side left" class:back class:field={shown} class:tinted={!!tint} class:bar-solid={onAndroid} use:glass={{ bloom: true }}>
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
  <button class="glass glass-pill bar-body side more" bind:this={trigger} class:covered={!!currentMenu} class:away={shown} class:tinted={!!tint} class:bar-solid={onAndroid} type="button" inert={shown}
    disabled={act?.disabled} aria-label={act?.label ?? t('web.menu')} aria-haspopup={act ? act.haspopup : 'menu'}
    aria-expanded={!act || act.haspopup ? !!currentMenu && currentMenu.props.anchor === trigger : undefined}
    onpointerdown={warm} onclick={press} use:glass={{ bloom: true }}>
    <span class="tone-base" aria-hidden="true"></span>
    {#if act}{#key act.icon}<span class="act" aria-hidden="true" in:turn|global out:turn|global={{ out: true }}>
      {#if act.icon}<act.icon size={17} strokeWidth={2.4} />{:else}{act.label}{/if}
    </span>{/key}
    {:else}<span class="dots" aria-hidden="true"><i></i><i></i><i></i><i></i></span>{/if}
  </button>
  {/if}
</header>

<style>
  /* Centre the 34 px pills on the 38 px capsule, with 10 px clearance on each side. */
  .found { position: fixed; inset: 0; z-index: calc(var(--z-nav) - 1); background: var(--bg);
    padding: var(--page-top) var(--gutter) var(--bottom); }
  .bar { position: absolute; inset: max(8px, calc(var(--safe-top) + (var(--tg-head) - 38px) / 2)) 0 auto; height: 38px;
    z-index: calc(var(--z-sheet) + 7); padding-inline: 12px; display: flex; align-items: center; pointer-events: none; }
  .side { position: relative; flex: none; width: var(--pill); height: 34px; border-radius: var(--r-full); background: none; color: var(--text);
    font: 600 var(--fs-sub)/1 var(--font-text); letter-spacing: -0.005em; pointer-events: auto;
    transition: transform 200ms var(--ease), opacity 180ms var(--ease), width 460ms var(--ease-spring); }
  /* The capsule's twins take the page's tint when glass is solid. */
  :global(html:is(.lowfx, .vt-solid, .glass-wake)) .side.tinted > .tone-base, .side.bar-solid.tinted > .tone-base,
  :global(html[data-theme='light'][data-sheet]) .side.tinted > .tone-base {
    background: linear-gradient(var(--fill), var(--fill)), linear-gradient(var(--tint-veil), var(--tint-veil)), var(--chrome-tint); }
  .side:active { transform: scale(var(--swell)); opacity: 1; }
  .face:active { transform: none; opacity: 1; } /* the left pill's face rides its pill's swell */
  .side :global(svg) { flex: none; }
  .more { position: absolute; right: 12px; top: 2px; display: flex; align-items: center; justify-content: center; }
  .more.away { opacity: 0; transform: translateX(12px) scale(.9); }
  .face::after { content: ''; position: absolute; inset: -5px 0; } /* 34 seen, 44 to the finger, on what takes the tap: the left pill's face, the right pill itself */
  .more > .tone-base::after { content: ''; position: absolute; inset: -5px 0; pointer-events: auto; }

  .more.covered, .more.covered > .tone-base::after { pointer-events: none; }
  .act { position: absolute; inset: 0; display: grid; place-items: center; pointer-events: none; }
  .dots { display: grid; grid-template-columns: repeat(2, 5px); gap: 4px; }
  .dots i { width: 5px; height: 5px; border-radius: var(--r-full); background: currentColor; }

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
    .side, .ico > i, .txt > i, .fld { transition: opacity 120ms linear !important; }
    .ico > i, .txt > i, .more.away { transform: none !important; }
  }
</style>
