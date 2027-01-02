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
  // the narrower «Close» (lib/tg closeIn); until then the window is 32 px
  // narrower on the left, then it grows into the freed space: late is harmless, early slides under the name. «Close» is in Telegram's own language, and it is
  // wider in most of them than in English: the Russian one ends ~9 px further right (two iPhones), close
  // enough to touch. So outside English and Kazakh (short words) the window gives up 10 px more on the left.
  import { onMount, untrack, type Component } from 'svelte';
  import { closeIn, inTelegram, on, onAndroid, tg } from '../lib/tg';
  import { countdown } from '../lib/time';
  import { glass } from './glass';
  import { chrome } from './chrome';
  import { motion } from './motion';
  import Emoji from './Emoji.svelte';

  // title: null = the live status speaks; neither: the capsule fades away (an empty glass pill between Telegram's buttons
  // looked broken).
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  // tint: the page on top is tinted (the event editor's overlay.tint): wherever the glass goes solid it takes its colour
  type Props = { live?: Live | null; title?: string | null; icon?: Component<any> | null; spin?: boolean; tint?: string | null };
  let { live = null, title = null, icon = null, spin = false, tint = null }: Props = $props();

  const phone = inTelegram && /^(ios|android)$/.test(tg.platform);
  let booting = $state(phone && closeIn() > 0);
  const wideClose = phone && !/^(en|kk)\b/i.test(tg.user?.language_code ?? 'en');

  let now = $state(Date.now() / 1000);
  // The screen on top outranks the live status.
  const mode = $derived(title ? 'title' : live ? 'live' : 'none');

  onMount(() => {
    if (!booting) return;
    let boot = 0;
    const wait = () => { clearTimeout(boot); boot = window.setTimeout(() => (booting = false), closeIn()); };
    wait();
    const off = on('fullscreenChanged', wait); // full screen came after us: counted from there
    return () => { clearTimeout(boot); off(); };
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

  // Short screen names shrink to the 11 px floor before clipping; their icon always stays visible.
  function fit(node: HTMLElement) {
    const run = () => {
      // the words' own fractional width, not scrollWidth: that rounds, and a title 0.03 px too wide read as fitting
      // and was cut ("Profi…" at 320 px)
      const ratio = () => { const r = document.createRange(); r.selectNodeContents(node); const w = r.getBoundingClientRect().width; return w ? node.getBoundingClientRect().width / w : 1; };
      node.style.fontSize = '';
      const k = ratio();
      if (k < 1) node.style.fontSize = `${Math.max(11, Math.floor(14 * k * 2) / 2)}px`;
    };
    const ro = new ResizeObserver(run); // the capsule widens after boot, on a narrow phone it starts smaller
    ro.observe(node.parentElement!);
    // a new title (a sheet opening): measured once the browser has laid it out, not at once (that laid out the sheet early)
    const later = () => { const once = new ResizeObserver(() => { once.disconnect(); run(); }); once.observe(node); };
    const mo = new MutationObserver(later);
    mo.observe(node, { childList: true, characterData: true, subtree: true });
    document.fonts?.addEventListener('loadingdone', run); // measured in the fallback font; a letter set may also load after the first one (`ready` is over by then)
    return { destroy: () => { ro.disconnect(); mo.disconnect(); document.fonts?.removeEventListener('loadingdone', run); } };
  }

  // a new name (a tab, a page, a sheet, a word of work) is one movement, a drum's turn: the old words go up and out
  // as the new ones come up under them, on one clock and one curve (the old ones used to be cut in the tap's frame,
  // and the new came out of a blur on a clock of their own). The old words are a copy taken before the name changes,
  // gone when the turn ends. The live status and a name change places the same way (.layer.off); a name that gives
  // the place back to the status leaves as such a copy too (its words were emptied in that frame)
  const TURN = 14; // px a line travels in a turn; the same in .layer.off
  let ttl: HTMLDivElement, said: string | null = null, rising: Animation | null = null, since = 0; // since: when a name took the live status's place
  $effect.pre(() => {
    const now = title;
    untrack(() => {
      const moves = said && now !== said && ttl?.isConnected && !('writing' in document.documentElement.dataset)
        && !matchMedia('(prefers-reduced-motion: reduce)').matches && !document.documentElement.classList.contains('lowfx');
      if (!said) since = performance.now();
      said = now;
      ttl?.parentElement?.querySelector('.ttl.old')?.remove(); // fast taps: one leaving at a time
      if (!moves) return;
      const { base: duration, ease: easing } = motion();
      // a name still on its way in leaves from where it is: its own turn's progress, or how long ago it began to take
      // the live status's place (a finger down on a tab wakes the tab's name, the tap changes it: that name was shown
      // whole for a frame over the status). No style is read inside the tap
      const o = rising?.playState === 'running' ? Number(rising.effect?.getComputedTiming().progress ?? 1) : Math.min(1, (performance.now() - since) / duration);
      if (o > 0.05) {
        const old = ttl.cloneNode(true) as HTMLElement;
        old.classList.add('old'); old.setAttribute('aria-hidden', 'true');
        ttl.after(old);
        // the old words are gone before the new ones show: two names never stand over each other (owner, Dec 31: "News" and "GPA Quest")
        old.animate([{ opacity: o, transform: 'none' }, { opacity: 0, offset: 0.45 }, { opacity: 0, transform: `translateY(${now ? -TURN : TURN}px)` }], { duration, easing, fill: 'forwards' }) // no new name: back down, the live status comes from above
          .finished.then(() => old.remove(), () => old.remove());
      }
      rising?.cancel();
      rising = now ? ttl.animate([{ opacity: 0, transform: `translateY(${TURN}px)` }, { opacity: 0, offset: 0.4 }, { opacity: 1, transform: 'none' }], { duration, easing }) : null;
    });
  });
  const liveTop = $derived.by(() => {
    if (!live) return '';
    const left = live.at - now;
    if (live.kind === 'event') return left > 0 ? countdown(left) : live.label;
    return live.label;
  });
</script>

<!-- its glass, clear or solid, is the top row's (base.css .top-glass). bar-solid: on Android its live blur over a sheet or the
     WebGL medal dropped the title for seconds -->
<div class="cap glass glass-pill bar-body top-glass" class:wide={wideClose} class:boot={booting} class:none={mode === 'none'} class:tinted={!!tint} class:bar-solid={onAndroid} inert={mode === 'none'} style:--chrome-tint={tint} use:glass={{ bloom: true }} use:chrome>
  <span class="tone-base" aria-hidden="true"></span><span class="tone-feed" aria-hidden="true"></span>
  <!-- live status -->
  <button class="layer live" class:off={mode !== 'live'} disabled={mode !== 'live'} aria-hidden={mode !== 'live' || undefined}
    onclick={() => live?.onopen?.()} aria-label={live ? `${liveTop} ${live.title}` : undefined}>
    {#if live}
      <span class="lv"><Emoji name={live.emoji} size={20} /></span>
      <span class="lt"><b class="num">{liveTop}</b> <i class="ellipsis">{live.title}</i></span>
    {/if}
  </button>
  <!-- the title of the view on top, else the tab's -->
  <div class="layer ttl" bind:this={ttl} class:spin class:off={mode !== 'title'}>{#if icon && title}{@const Icon = icon}<Icon size={16} strokeWidth={2.4} />{/if}<span class="ellipsis" use:fit>{title ?? ''}</span></div>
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
  .cap > .tone-feed { background-color: rgb(var(--feed-rgb, 24 28 44) / 0.45); }
  :global(html.lowfx) .cap > .tone-feed { background-color: rgb(var(--feed-rgb, 24 28 44) / 0.9); } /* the Feed's slide, near solid */
  /* over the Feed (chrome.ts): dark glass tinted by the slide, the dark palette past the halfway point */
  .cap:global([data-feed]) { --text: #FFFFFF; --text-2: rgba(255, 255, 255, 0.72); --bg: #0A0F24; }
  /* over a sheet or a full-screen view it says that view's title and takes no taps */
  :global(html[data-sheet]) .cap { z-index: calc(var(--z-sheet) + 5); pointer-events: none; }
  /* nothing to say (a tab whose large title is in view, no live status): the glass fades away */
  .cap.none { opacity: 0; transform: translateY(-4px) scale(0.94); pointer-events: none; transition: width var(--t-slow) var(--ease), opacity var(--t-base), transform var(--t-base) var(--ease); }
  .cap:not(.none) { transition: width var(--t-slow) var(--ease), opacity var(--t-base), transform var(--t-slow) var(--ease-spring); }
  @keyframes capIn { from { opacity: 0; transform: translateY(-8px) scale(0.94); } }

  .layer {
    position: absolute; inset: 3px; display: flex; align-items: center;
    transition: opacity var(--t-base) var(--ease), transform var(--t-base) var(--ease); /* one clock; no blur on the way: it was animated on every title change */
  }
  /* the live status and a screen's name change places as one drum's turn: the name waits below, the status above */
  .layer.off { opacity: 0; transform: translateY(14px); pointer-events: none; }
  .live.off { transform: translateY(-14px); }

  .live { gap: 8px; padding: 0 12px 0 0; text-align: left; }
  @media (max-width: 340px) { .live { padding-right: 2px; } } /* the top word still whole on the narrowest phones */
  .lv { width: 32px; height: 32px; border-radius: 50%; background: var(--fill); display: flex; align-items: center; justify-content: center; flex: none; }
  .lt { display: flex; flex-direction: column; min-width: 0; line-height: 1.1; }
  .lt b { font: 700 13px/1.1 var(--font-text); letter-spacing: 0.01em; }
  .lt i { font: 500 11.5px/1.2 var(--font-text); font-style: normal; color: var(--text-2); }

  .ttl { justify-content: center; gap: 7px; font: 650 14px/1 var(--font-text); letter-spacing: -0.01em; padding: 0 14px;
    pointer-events: none; } /* words only: a name on its way out lies over the live status, whose tap it is */
  .ttl :global(svg) { flex: none; opacity: 0.8; }
  @media (max-width: 340px) { .ttl { padding: 0 10px; } } /* 320 px: a title at the 11 px floor still whole ("New award") */
  .ttl.spin :global(svg) { animation: spin 0.9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
