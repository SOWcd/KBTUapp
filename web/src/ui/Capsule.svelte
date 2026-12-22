<script module lang="ts">
  export type Live = { kind: 'event' | 'class' | 'checkin'; title: string; at: number; until?: number; emoji: string; tint: string; label: string; onopen?: () => void };
</script>

<script lang="ts">
  // The capsule: one liquid-glass object at the top, between Telegram's own buttons, that
  // always says where you are and what's happening now: the title of the view on top (a sheet, a full-screen view, else
  // the tab), or the live status (an event today, a class soon) when nothing is on top. It never switches pages
  // (one tab, one screen).
  //
  // Geometry is the prototype's, approved on an iPhone: a 184 px window whose right edge sits 94 px
  // right of centre. On a phone Telegram's left button first shows the app name, then turns into
  // the narrower «Close» about 2.5 s after the webview opens; until then the window is 32 px
  // narrower on the left, then it grows into the freed space. «Close» is in Telegram's own language, and it is
  // wider in most of them than in English: the Russian one ends ~9 px further right (two iPhones), close
  // enough to touch. So outside English and Kazakh (short words) the window gives up 10 px more on the left.
  import { onMount, untrack, type Component } from 'svelte';
  import { inTelegram, onAndroid, tg } from '../lib/tg';
  import { countdown } from '../lib/time';
  import { backOut } from 'svelte/easing';
  import { calm } from './fold';
  import { glass } from './glass';
  import { chrome } from './chrome';
  import Emoji from './Emoji.svelte';

  // title: null = the live status speaks; neither: the capsule fades away (an empty glass pill between Telegram's buttons
  // looked broken). mark: the icon alone (a sheet that names itself in its own header)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  // tint: the page on top is tinted (the event editor's overlay.tint): wherever the glass goes solid it takes its colour
  type Props = { live?: Live | null; title?: string | null; icon?: Component<any> | null; spin?: boolean; mark?: boolean; tint?: string | null;
    // the tab's one action (the Forum's pen, lib/ux.ts penLook): a disc at the capsule's end; whole: the capsule itself, under its own words
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    action?: { icon?: Component<any>; label: string; run: (e: MouseEvent) => void } | null; whole?: boolean };
  let { live = null, title = null, icon = null, spin = false, mark = false, tint = null, action = null, whole = false }: Props = $props();
  const pop = (_: Element) => ({ duration: calm() ? 0 : 260, easing: backOut, css: (k: number) => `opacity: ${Math.min(1, k * 1.5)}; transform: scale(${0.5 + 0.5 * k})` });

  const BOOT_MS = 2550; // from the webview opening; matched to Telegram's «KBTU App» → «Close» on iPhone
  const phone = inTelegram && /^(ios|android)$/.test(tg.platform);
  let booting = $state(phone && performance.now() < BOOT_MS);
  const wideClose = phone && !/^(en|kk)\b/i.test(tg.user?.language_code ?? 'en');

  let now = $state(Date.now() / 1000);
  // a sheet's mark outranks the live status, as its title does: the sheet on top is what the capsule names
  const mode = $derived(title ? 'title' : mark && icon ? 'mark' : live ? 'live' : 'none');

  onMount(() => {
    const boot = booting ? setTimeout(() => (booting = false), BOOT_MS - performance.now()) : undefined;
    return () => clearTimeout(boot);
  });
  // the clock ticks each second only while it is on screen counting down to an event (hh:mm:ss); every other status is
  // a fixed label (the anthem's time left comes ready from App), so it reads no clock and nothing ticks
  const counting = $derived(mode === 'live' && live?.kind === 'event' && live.at > now);
  $effect(() => {
    if (!counting) return;
    untrack(() => (now = Date.now() / 1000)); // it may have stood still since the last countdown
    const tick = setInterval(() => (now = Date.now() / 1000), 1000);
    return () => clearInterval(tick);
  });

  // a title shrinks to fit before it is cut (the award title was cut on a narrow capsule); 11 px is the floor. Every
  // view keeps its icon (owner, Nov 20: "People of the app" lost it): the words shrink to the 11 px floor first, and only a title
  // too long even then lets the icon step aside; a spinner stays (it says work is under way)
  function fit(node: HTMLElement) {
    const run = () => {
      const icon = node.previousElementSibling as SVGElement | null, hide = icon && !node.parentElement!.classList.contains('spin');
      // the words' own fractional width, not scrollWidth: that rounds, and a title 0.03 px too wide read as fitting
      // and was cut ("Profi…" at 320 px)
      const ratio = () => { const r = document.createRange(); r.selectNodeContents(node); const w = r.getBoundingClientRect().width; return w ? node.getBoundingClientRect().width / w : 1; };
      node.style.fontSize = ''; if (icon) icon.style.display = '';
      let k = ratio();
      if (k < 11 / 14 && hide) { icon.style.display = 'none'; k = ratio(); }
      if (k < 1) node.style.fontSize = `${Math.max(11, Math.floor(14 * k * 2) / 2)}px`;
    };
    const ro = new ResizeObserver(run); // the capsule widens after boot, on a narrow phone it starts smaller
    ro.observe(node.parentElement!);
    // a new title (a sheet opening): measured once the browser has laid it out, not at once (that laid out the sheet early)
    const later = () => { const once = new ResizeObserver(() => { once.disconnect(); run(); }); once.observe(node); };
    const mo = new MutationObserver(later);
    mo.observe(node, { childList: true, characterData: true, subtree: true });
    document.fonts?.ready.then(run); // the first measure may be in the fallback font
    return { destroy: () => { ro.disconnect(); mo.disconnect(); } };
  }

  // a new name (a tab, a page, a sheet, a word of work): it rises in out of a blur while the glass resizes, never a
  // flat swap (else it switches like a toggle)
  const COUNT = /^\d+ \/ \d+$/; // a photo viewer's "3 / 12" ticks over plainly: a blur on every swipe smeared it
  let ttl: HTMLDivElement, said: string | null = null;
  $effect(() => {
    const now = title;
    if (said && now && now !== said && !(COUNT.test(said) && COUNT.test(now)) && ttl && !('writing' in document.documentElement.dataset) && !matchMedia('(prefers-reduced-motion: reduce)').matches && !document.documentElement.classList.contains('lowfx'))
      ttl.animate([{ opacity: 0, transform: 'translateY(7px) scale(0.94)', filter: 'blur(5px)' }, { opacity: 1, transform: 'none', filter: 'none' }],
        { duration: 380, easing: 'cubic-bezier(.2, .9, .25, 1.15)' });
    said = now;
  });

  const liveTop = $derived.by(() => {
    if (!live) return '';
    const left = live.at - now;
    if (live.kind === 'event') return left > 0 ? countdown(left) : live.label;
    return live.label;
  });
</script>

<div class="cap glass glass-pill" class:wide={wideClose} class:boot={booting} class:none={mode === 'none'} class:tinted={!!tint} class:has={!!action && !whole} class:flat={onAndroid} style:--chrome-tint={tint} use:glass={{ bloom: true }} use:chrome>
  <span class="tone-base" aria-hidden="true"></span><span class="tone-feed" aria-hidden="true"></span>
  <!-- live status -->
  <button class="layer live" class:off={mode !== 'live'} onclick={() => live?.onopen?.()} aria-label={live ? `${liveTop} ${live.title}` : undefined}>
    {#if live}
      <span class="lv"><Emoji name={live.emoji} size={20} /></span>
      <span class="lt"><b class="num">{liveTop}</b> <i class="ellipsis">{live.title}</i></span>
    {/if}
  </button>
  <!-- the title of the view on top, else the tab's -->
  <div class="layer ttl" bind:this={ttl} class:spin class:mk={mode === 'mark'} class:off={mode !== 'title' && mode !== 'mark'}>{#if icon && (title || mode === 'mark')}{@const Icon = icon}<Icon size={mode === 'mark' ? 18 : 16} strokeWidth={2.4} />{/if}<span class="ellipsis" use:fit>{title ?? ''}</span></div>
  {#if action}{@const Act = action.icon}<button class="act" class:whole type="button" aria-label={action.label} onclick={action.run} transition:pop>{#if Act && !whole}<Act size={16} strokeWidth={2.4} />{/if}</button>{/if}
</div>

<style>
  .cap {
    position: absolute; z-index: var(--z-capsule);
    top: max(8px, calc(var(--safe-top) + (var(--tg-head) - 38px) / 2));
    right: max(calc(50% - 94px), 96px); width: min(184px, calc(100vw - 198px)); height: 38px;
    border-radius: var(--r-full); overflow: hidden;
    background: none;
    transition: width var(--t-slow) var(--ease), opacity var(--t-base);
    animation: capIn var(--t-spring) var(--ease-bounce) backwards;
  }
  /* Android: the pill's live blur over a sheet or the WebGL medal dropped its title for seconds */
  .cap.flat { -webkit-backdrop-filter: none; backdrop-filter: none; }
  .cap.flat > .tone-base { background: var(--glass-solid); }
  .cap.wide { width: min(174px, calc(100vw - 208px)); }
  /* our own pills flank it (StandaloneBar; outside Telegram, and in it on a computer): centred, 10 px from each; away
     while the bar is a search field */
  :global(:root[data-pills]) .cap, :global(:root[data-pills]) .cap.wide, :global(:root[data-pills]) .cap.boot {
    right: calc(22px + var(--pill)); width: calc(var(--col) - 44px - 2 * var(--pill)); }
  @media (min-width: 800px) {
    :global(:root[data-pills]) .cap, :global(:root[data-pills]) .cap.wide, :global(:root[data-pills]) .cap.boot {
      right: calc((var(--col) - 360px) / 2); width: 360px;
    }
  }
  :global(:root[data-search]) .cap { opacity: 0; pointer-events: none; }
  .cap.boot { width: min(152px, calc(100vw - 230px)); }
  .cap > .tone-base { background: var(--glass-bar); } /* the tab bar's body */
  .cap > .tone-feed { background-color: rgb(var(--feed-rgb, 24 28 44) / 0.45); }
  :global(html.lowfx) .cap > .tone-feed { background-color: rgb(var(--feed-rgb, 24 28 44) / 0.9); } /* the Feed's slide, near solid */
  /* over the Feed (chrome.ts): dark glass tinted by the slide, the dark palette past the halfway point */
  .cap:global([data-feed]) { --text: #FFFFFF; --text-2: rgba(255, 255, 255, 0.72); --bg: #0A0F24; }
  /* over a sheet or a full-screen view it says that view's title and takes no taps */
  :global(html[data-sheet]) .cap { z-index: calc(var(--z-sheet) + 5); pointer-events: none; }
  /* under a sheet, both themes: solid glass, no live blur (light: glass over the dark scrim was a grey pill; dark: its
     backdrop filter was recomposited under every sheet's opening) */
  :global(html[data-sheet]) .cap { -webkit-backdrop-filter: none; backdrop-filter: none; }
  :global(html[data-sheet]) .cap > .tone-base { background: var(--glass-solid); }
  /* solid over a tinted page (Android, power saving, the theme switch, glass-wake, under a sheet): no colour comes
     through a solid fill, so it takes the page's own mix (its tint under the ground's veil), a step lighter (--fill),
     never plain --glass-solid (a black pill on a blue page). StandaloneBar's side pills do the same */
  :global(html:is(.lowfx, .vt-solid, .glass-wake)) .cap.tinted > .tone-base, .cap.flat.tinted > .tone-base,
  :global(html[data-sheet]) .cap.tinted > .tone-base {
    background: linear-gradient(var(--fill), var(--fill)), linear-gradient(var(--tint-veil), var(--tint-veil)), var(--chrome-tint); }
  /* nothing to say (a tab whose large title is in view, no live status): the glass fades away */
  .cap.none { opacity: 0; transform: translateY(-4px) scale(0.94); pointer-events: none; transition: width var(--t-slow) var(--ease), opacity var(--t-base), transform var(--t-base) var(--ease); }
  .cap:not(.none) { transition: width var(--t-slow) var(--ease), opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  @keyframes capIn { from { opacity: 0; transform: translateY(-8px) scale(0.94); } }

  .layer {
    position: absolute; inset: 3px; display: flex; align-items: center;
    transition: opacity var(--t-base) var(--ease), transform var(--t-slow) var(--ease-spring), right var(--t-base) var(--ease); /* no blur on the way: it was animated on every title change */
  }
  /* the action's disc holds the capsule's end: the words step aside for it */
  .cap.has > .layer { right: 38px; }
  .act { position: absolute; top: 3px; right: 3px; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center;
    background: var(--text); color: var(--bg); transition: transform var(--t-fast) var(--ease); }
  .act::after { content: ''; position: absolute; inset: -3px -3px -3px -9px; } /* 32 seen, 44 across to the finger */
  .act:active { transform: scale(var(--swell)); opacity: 1; }
  /* the whole capsule is the button: nothing drawn over its words, the glass itself answers the finger */
  .act.whole { inset: 0; width: auto; height: auto; border-radius: inherit; background: none; }
  .act.whole::after { content: none; }
  .cap:has(> .act.whole:active) { transform: scale(0.96); }
  .layer.off { opacity: 0; transform: translateY(10px) scale(0.92); pointer-events: none; }
  .live.off { transform: translateY(-10px) scale(0.92); }

  .live { gap: 8px; padding: 0 12px 0 0; text-align: left; }
  @media (max-width: 340px) { .live { padding-right: 2px; } } /* the top word still whole on the narrowest phones */
  .lv { width: 32px; height: 32px; border-radius: 50%; background: var(--fill); display: flex; align-items: center; justify-content: center; flex: none; }
  .lt { display: flex; flex-direction: column; min-width: 0; line-height: 1.1; }
  .lt b { font: 700 13px/1.1 var(--font-text); letter-spacing: 0.01em; }
  .lt i { font: 500 11.5px/1.2 var(--font-text); font-style: normal; color: var(--text-2); }

  .ttl { justify-content: center; gap: 7px; font: 650 14px/1 var(--font-text); letter-spacing: -0.01em; padding: 0 14px; }
  .ttl :global(svg) { flex: none; opacity: 0.8; }
  @media (max-width: 340px) { .ttl { padding: 0 10px; } } /* 320 px: a title at the 11 px floor still whole ("New award") */
  .ttl.mk { gap: 0; }
  .ttl.spin :global(svg) { animation: spin 0.9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
