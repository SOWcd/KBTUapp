<script lang="ts" module>
  import { api } from '../../lib/api';
  import type { DeckStats } from '../../lib/api/types';

  /** the numbers, or null for anyone but the creator (the server's 404), signed out or offline: main.ts opens the app then */
  export const load = (): Promise<DeckStats | null> => api.deckStats().catch(() => null);
</script>

<script lang="ts">
  // The creator's slides for the university at /smp, his alone (main.ts): what the app is, its live totals (counts
  // only, never a person), what is built and what he asks of KBTU. Paged by a tap (the left third goes back), a swipe,
  // the arrow keys or a clicker (PageUp / PageDown); F is the full screen. The slide is kept in the address (#3).
  // Three looks while the owner picks one, ?v=a|b|c (V switches): a: the app's own, glass and cards on black;
  // b: a light printed page; c: a centred keynote. The two he doesn't pick go, with their [data-v] rules.
  import Maximize from '@lucide/svelte/icons/maximize';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import { dw, type DeckWord } from '../../lib/i18n/smp';

  let { stats }: { stats: DeckStats } = $props();

  const LOOKS = ['a', 'b', 'c'], N = 6;
  const asked = new URLSearchParams(location.search).get('v') ?? '';
  let look = $state(LOOKS.includes(asked) ? asked : 'a');
  let at = $state(Math.max(0, Math.min(N - 1, (parseInt(location.hash.slice(1)) || 1) - 1)));
  const keep = () => history.replaceState(null, '', `${location.pathname}?v=${look}#${at + 1}`);
  const go = (to: number) => { at = Math.max(0, Math.min(N - 1, to)); keep(); };
  const full = () => void (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.())?.catch(() => {});

  function key(e: KeyboardEvent) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    if (k === 'ArrowRight' || k === 'ArrowDown' || k === 'PageDown' || (k === ' ' && !(e.target instanceof HTMLButtonElement))) go(at + 1);
    else if (k === 'ArrowLeft' || k === 'ArrowUp' || k === 'PageUp') go(at - 1);
    else if (k === 'Home') go(0);
    else if (k === 'End') go(N - 1);
    else if (k === 'f' || k === 'F') full();
    else if (k === 'v' || k === 'V') { look = LOOKS[(LOOKS.indexOf(look) + 1) % LOOKS.length]; keep(); }
    else return;
    e.preventDefault();
  }

  // a swipe pages too; the tap it ends with is not a second page
  let x0 = 0, swiped = 0;
  const down = (e: TouchEvent) => { x0 = e.touches[0].clientX; };
  const up = (e: TouchEvent) => {
    const dx = e.changedTouches[0].clientX - x0;
    if (Math.abs(dx) > 40) { swiped = Date.now(); go(at + (dx < 0 ? 1 : -1)); }
  };
  const tap = (d: number) => { if (Date.now() - swiped > 500) go(at + d); };

  const num = new Intl.NumberFormat('ru');
  const FEATURES = [1, 2, 3, 4, 5, 6], ASKS = [1, 2, 3, 4], BUILT = [1, 2, 3, 4, 5];
  const TILES = (['month', 'clubs', 'events', 'tickets', 'checkins', 'friendships'] as const).filter((k) => stats[k] > 0);
  const SHOTS = ['afisha', 'ticket', 'map'];
  // the growth line in a 100 x 30 box, its area under it
  const line = $derived.by(() => {
    const g = stats.growth, top = Math.max(...g, 1);
    return g.length < 2 ? '' : g.map((y, i) => `${((i / (g.length - 1)) * 100).toFixed(2)},${(29 - (y / top) * 28).toFixed(2)}`).join(' ');
  });
  const ix = (n: number) => String(n).padStart(2, '0');
</script>

<svelte:window onkeydown={key} ontouchstart={down} ontouchend={up} />

{#snippet head(n: number, area: 'what' | 'num' | 'built' | 'ask')}
  <header>
    <p class="eye"><b>{ix(n)}</b>{dw(`${area}.eye`)}</p>
    <h2>{dw(`${area}.h`)} <em>{dw(`${area}.h2`)}</em></h2>
  </header>
{/snippet}

<main class="deck theme-{look === 'b' ? 'light' : 'dark'}" data-v={look}>
  <div class="bg" aria-hidden="true"><i></i><i></i><i></i><span class="wm"><KbtuMark size={280} /></span></div>
  <button class="zone prev" onclick={() => tap(-1)} aria-label={dw('prev')} disabled={at === 0}></button>
  <button class="zone next" onclick={() => tap(1)} aria-label={dw('next')} disabled={at === N - 1}></button>

  <section class="s cover" class:on={at === 0} class:past={at > 0} inert={at !== 0}>
    <p class="eye">{dw('cover.eye')}</p>
    <h1><span class="mark"><KbtuMark size={64} /></span>KBTU App</h1>
    <p class="lead">{dw('cover.lead')}</p>
    <p class="foot">{dw('cover.foot')} · kbtu.sow.kz</p>
  </section>

  <section class="s" class:on={at === 1} class:past={at > 1} inert={at !== 1}>
    {@render head(1, 'what')}
    <ul class="grid g3">
      {#each FEATURES as n (n)}
        <li class="card"><b class="ix">{ix(n)}</b><strong>{dw(`what.${n}` as DeckWord)}</strong><span>{dw(`what.${n}s` as DeckWord)}</span></li>
      {/each}
    </ul>
  </section>

  <section class="s" class:on={at === 2} class:past={at > 2} inert={at !== 2}>
    {@render head(2, 'num')}
    <div class="trac">
      <div class="hero card">
        <b class="big">{num.format(stats.students)}</b>
        <span>{dw('num.students')}</span>
        {#if line}
          <svg class="spark" viewBox="0 0 100 30" preserveAspectRatio="none" role="img" aria-label={dw('num.growth')}>
            <polygon points="0,30 {line} 100,30" /><polyline points={line} />
          </svg>
          <small>{dw('num.growth')}</small>
        {/if}
      </div>
      <ul class="grid tiles">
        {#each TILES as k (k)}
          <li class="card"><strong class="n">{num.format(stats[k])}</strong><span>{dw(`num.${k}`)}</span></li>
        {/each}
      </ul>
    </div>
    <p class="note">{dw('num.note')}</p>
  </section>

  <section class="s" class:on={at === 3} class:past={at > 3} inert={at !== 3}>
    <div class="built">
      <div>
        {@render head(3, 'built')}
        <ul class="pts">
          {#each BUILT as n (n)}<li>{dw(`built.${n}` as DeckWord)}</li>{/each}
        </ul>
      </div>
      <div class="phones" aria-hidden="true">
        {#each SHOTS as f (f)}<img src="/pitch/{f}.webp" alt="" width="780" height="1688" loading="lazy" decoding="async" />{/each}
      </div>
    </div>
  </section>

  <section class="s" class:on={at === 4} class:past={at > 4} inert={at !== 4}>
    {@render head(4, 'ask')}
    <ol class="grid asks">
      {#each ASKS as n (n)}
        <li class="card"><b class="ix">{ix(n)}</b><strong>{dw(`ask.${n}` as DeckWord)}</strong><span>{dw(`ask.${n}s` as DeckWord)}</span></li>
      {/each}
    </ol>
  </section>

  <section class="s end" class:on={at === 5} inert={at !== 5}>
    <h1>{dw('end.h')} <em>{dw('end.h2')}</em></h1>
    <p class="lead">{dw('end.lead', { n: num.format(stats.students) })}</p>
    <p class="foot"><span class="mark"><KbtuMark size={22} /></span>kbtu.sow.kz</p>
  </section>

  <div class="bar" class:glass={look === 'a'} class:glass-pill={look === 'a'}>
    <span class="dots" aria-hidden="true">{#each { length: N } as _, i (i)}<i class:on={i === at} class:done={i < at}></i>{/each}</span>
    <span class="num">{dw('of', { n: ix(at + 1), total: ix(N) })}</span>
    {#if document.fullscreenEnabled}<button class="fs" onclick={full} aria-label={dw('full')}><Maximize size={18} /></button>{/if}
  </div>
</main>

<style>
  /* one unit for every size: a slide is a picture that scales whole with its screen, a projector's or a phone's */
  .deck { --u: min(1vw, 1.6vh); --h1: calc(var(--u) * 9); --h2: calc(var(--u) * 5); --lead: calc(var(--u) * 2.1); --body: calc(var(--u) * 1.5);
    --cap: calc(var(--u) * 1.05); --big: calc(var(--u) * 9.6); --pad: calc(var(--u) * 7); --gap: calc(var(--u) * 1.2);
    position: fixed; inset: 0; overflow: hidden; background: var(--bg); color: var(--text); font-family: var(--font-display);
    -webkit-user-select: none; user-select: none; }
  @media (max-aspect-ratio: 1/1) {
    .deck { --u: min(2.56vw, 1.18vh); --h1: calc(var(--u) * 5.6); --h2: calc(var(--u) * 3.5); --lead: calc(var(--u) * 1.8); --cap: calc(var(--u) * 1.15);
      --big: calc(var(--u) * 7.4); --pad: calc(var(--u) * 2.4); --gap: var(--u); }
  }

  .zone { position: absolute; top: 0; bottom: 0; padding: 0; border: 0; background: none; cursor: pointer; -webkit-tap-highlight-color: transparent; }
  .zone:disabled { cursor: default; }
  .zone:focus-visible { outline: none; }
  .prev { left: 0; width: 33%; }
  .next { right: 0; width: 67%; }

  .s { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center; gap: calc(var(--u) * 2.8);
    padding: calc(var(--safe-top) + var(--u) * 5) var(--pad) calc(var(--safe-bottom) + var(--u) * 8); pointer-events: none;
    opacity: 0; visibility: hidden; transform: translateX(3%);
    transition: opacity var(--t-slow) var(--ease), transform var(--t-slow) var(--ease-spring), visibility 0s var(--t-slow); }
  .s.past { transform: translateX(-3%); }
  .s.on { opacity: 1; visibility: visible; transform: none; transition-delay: 0s; }
  @media (prefers-reduced-motion: reduce) { .s { transition: none; transform: none; } }

  p, h1, h2, ul, ol { margin: 0; padding: 0; list-style: none; }
  header { display: grid; gap: calc(var(--u) * 1.6); }
  .eye { display: flex; gap: 0.9em; font: 600 var(--cap)/1 var(--font-text); letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-3); }
  .eye b { font-weight: 600; color: var(--accent-text); font-variant-numeric: tabular-nums; }
  h1 { font-size: var(--h1); font-weight: 700; line-height: 0.98; letter-spacing: -0.04em; }
  h2 { font-size: var(--h2); font-weight: 700; line-height: 1.02; letter-spacing: -0.035em; }
  .end h1 { font-size: calc(var(--h1) * 0.7); }
  h1 em, h2 em { display: block; font-style: normal; font-weight: var(--fw-light); color: var(--text-2); }
  .lead { max-width: 26em; font-size: var(--lead); font-weight: 450; line-height: 1.3; letter-spacing: -0.015em; color: var(--text-2); }
  .foot { display: flex; align-items: center; gap: 0.7em; font: 600 var(--cap)/1 var(--font-text); letter-spacing: 0.04em; color: var(--text-3); }
  .mark { display: inline-flex; }
  .mark :global(svg) { width: 1.6em; height: auto; }
  h1 .mark { display: flex; margin-bottom: 0.32em; }
  h1 .mark :global(svg) { width: 0.62em; }
  .note { font: 450 var(--cap)/1.3 var(--font-text); color: var(--text-3); }

  /* the lights of the app's loading screen, still: plain gradients, nothing blurred */
  .bg i { position: absolute; width: 110vmax; height: 110vmax; border-radius: 50%; background: radial-gradient(closest-side, var(--c), transparent); opacity: 0.34; }
  .bg i:nth-child(1) { --c: var(--accent); left: -45vmax; top: -62vmax; }
  .bg i:nth-child(2) { --c: var(--accent-2); right: -52vmax; bottom: -66vmax; opacity: 0.3; }
  .bg i:nth-child(3) { --c: var(--tile-teal); right: -40vmax; top: -70vmax; opacity: 0.12; }
  .wm { display: none; }

  .grid { display: grid; gap: var(--gap); }
  .g3 { grid-template-columns: repeat(3, 1fr); }
  .asks { grid-template-columns: repeat(2, 1fr); }
  .tiles { grid-template-columns: repeat(3, 1fr); }
  .card { display: flex; flex-direction: column; gap: calc(var(--u) * 0.7); padding: calc(var(--u) * 2); border-radius: var(--r-l);
    background: var(--surface); box-shadow: var(--card-rim); font: 450 var(--body)/1.3 var(--font-text); color: var(--text-2); }
  .card strong { font: 700 calc(var(--body) * 1.35)/1.12 var(--font-display); letter-spacing: -0.022em; color: var(--text); }
  .ix { margin-bottom: calc(var(--u) * 0.9); font: 600 var(--cap)/1 var(--font-text); letter-spacing: 0.08em; color: var(--accent-text); font-variant-numeric: tabular-nums; }
  .asks .card { padding: calc(var(--u) * 2.6); }
  .asks strong { font-size: calc(var(--body) * 1.9); }
  .card .n { font: 800 calc(var(--u) * 4.2)/1 var(--font-display); letter-spacing: -0.04em; font-variant-numeric: tabular-nums; }

  .trac { display: grid; grid-template-columns: 5fr 7fr; gap: var(--gap); }
  .hero { justify-content: flex-end; position: relative; overflow: hidden; }
  .big { font: 800 var(--big)/0.9 var(--font-display); letter-spacing: -0.05em; color: var(--text); font-variant-numeric: tabular-nums; }
  .spark { display: block; width: 100%; height: calc(var(--u) * 7); margin-top: calc(var(--u) * 1.6); overflow: visible; }
  .spark polyline { fill: none; stroke: var(--accent-text); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; vector-effect: non-scaling-stroke; }
  .spark polygon { fill: var(--accent-soft); }
  small { font: 600 var(--cap)/1 var(--font-text); letter-spacing: 0.04em; color: var(--text-3); }

  .built { display: grid; grid-template-columns: 1fr auto; align-items: center; gap: calc(var(--u) * 5); }
  .built > div:first-child { display: grid; gap: calc(var(--u) * 3.2); }
  .pts { display: grid; gap: calc(var(--u) * 1.5); font: 450 calc(var(--body) * 1.2)/1.25 var(--font-text); letter-spacing: -0.012em; color: var(--text-2); }
  .pts li { display: flex; gap: 0.7em; max-width: 26em; }
  .pts li::before { content: ''; flex: none; width: 0.36em; height: 0.36em; margin-top: 0.46em; border-radius: 50%; background: var(--accent-text); }
  .phones { display: flex; gap: calc(var(--u) * 1.6); align-items: center; }
  .phones img { display: block; width: auto; height: calc(var(--u) * 31); border-radius: calc(var(--u) * 2); box-shadow: var(--elev-4), 0 0 0 1px var(--line-2); }
  .phones img:nth-child(2) { transform: translateY(calc(var(--u) * -2.4)); }

  .bar { position: absolute; left: 50%; bottom: calc(var(--safe-bottom) + var(--u) * 2.2); z-index: 1; display: flex; align-items: center; gap: var(--s-3);
    height: var(--ctl-m); padding: 0 var(--s-2) 0 var(--s-4); border-radius: var(--r-full); transform: translateX(-50%); }
  .bar:not(:has(.fs)) { padding-right: var(--s-4); }
  .dots { display: flex; gap: 6px; }
  .dots i { width: 6px; height: 6px; border-radius: var(--r-full); background: var(--text-3); opacity: 0.6; transition: width var(--t-base) var(--ease), opacity var(--t-fast); }
  .dots i.on { width: 20px; background: var(--text); opacity: 1; }
  .num { font: 600 var(--fs-cap)/1 var(--font-text); letter-spacing: 0.04em; color: var(--text-2); font-variant-numeric: tabular-nums; }
  .fs { display: grid; place-items: center; width: var(--ctl-s); height: var(--ctl-s); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--text-2); cursor: pointer; }

  @media (max-aspect-ratio: 1/1) {
    .s { justify-content: flex-start; gap: calc(var(--u) * 2); padding-top: calc(var(--safe-top) + var(--u) * 6); }
    .cover, .end { justify-content: center; }
    .g3, .tiles { grid-template-columns: repeat(2, 1fr); }
    .asks, .trac, .built { grid-template-columns: 1fr; }
    .card { padding: calc(var(--u) * 1.5); border-radius: var(--r-m); }
    .asks .card { padding: calc(var(--u) * 1.8); }
    .asks strong { font-size: calc(var(--body) * 1.45); }
    .ix { margin-bottom: calc(var(--u) * 0.3); }
    .card .n { font-size: calc(var(--u) * 2.9); }
    .spark { height: calc(var(--u) * 4); margin-top: var(--u); }
    .tiles .card span { font-size: calc(var(--u) * 1.3); }
    .built { gap: calc(var(--u) * 2.6); }
    .built > div:first-child { gap: calc(var(--u) * 2.2); }
    .pts { gap: var(--u); font-size: var(--body); }
    .phones { justify-content: center; }
    .phones img { height: calc(var(--u) * 23); }
    .phones img:nth-child(2) { transform: translateY(calc(var(--u) * -1.2)); }
  }

  /* ---- b: a printed page. Light, no cards: rows on hairlines, big numerals, the accent kept for the one number ---- */
  [data-v='b'] .bg { display: none; }
  [data-v='b'].deck::before { content: ''; position: absolute; inset: calc(var(--u) * 1.6); border-radius: var(--r-xl); background: var(--surface-solid); box-shadow: var(--elev-2); }
  [data-v='b'] .eye b, [data-v='b'] .ix { color: var(--text-3); }
  [data-v='b'] :is(h1, h2) em { color: var(--text-3); }
  [data-v='b'] .grid { gap: 0 calc(var(--u) * 4); }
  [data-v='b'] .card { padding: calc(var(--u) * 1.5) 0; border-radius: 0; background: none; box-shadow: none; border-top: 1px solid var(--line-2); }
  [data-v='b'] :is(.g3, .asks) .card { display: grid; grid-template-columns: 2.6em 1fr; column-gap: 0; }
  [data-v='b'] :is(.g3, .asks) .ix { grid-row: span 2; margin: 0.35em 0 0; }
  [data-v='b'] .g3 { grid-template-columns: repeat(2, 1fr); }
  [data-v='b'] .asks { grid-template-columns: 1fr; max-width: calc(var(--u) * 62); }
  [data-v='b'] .asks .card { grid-template-columns: 2.6em 20em 1fr; align-items: baseline; }
  [data-v='b'] .asks .ix { grid-row: auto; margin: 0; }
  [data-v='b'] .asks strong { font-size: calc(var(--body) * 1.6); }
  [data-v='b'] .trac { gap: calc(var(--u) * 6); }
  [data-v='b'] .hero { border-top: 0; padding-top: 0; }
  [data-v='b'] .big { color: var(--accent); }
  [data-v='b'] .tiles { grid-template-columns: 1fr; align-content: end; }
  [data-v='b'] .tiles .card { flex-direction: row-reverse; justify-content: space-between; align-items: baseline; padding: calc(var(--u) * 0.9) 0; }
  [data-v='b'] .card .n { font-size: calc(var(--u) * 2.6); font-weight: 700; }
  [data-v='b'] .pts li::before { background: var(--text); }
  [data-v='b'] .bar { left: auto; right: calc(var(--u) * 5); bottom: calc(var(--safe-bottom) + var(--u) * 4); transform: none; padding: 0; }
  [data-v='b'] .dots { display: none; }
  @media (max-aspect-ratio: 1/1) {
    [data-v='b'].deck::before { inset: var(--s-2); border-radius: var(--r-l); }
    [data-v='b'] .s { padding-left: calc(var(--u) * 3.2); padding-right: calc(var(--u) * 3.2); }
    [data-v='b'] .g3 { grid-template-columns: 1fr; }
    [data-v='b'] .card { padding: calc(var(--u) * 1.1) 0; }
    [data-v='b'] .asks .card { grid-template-columns: 2.6em 1fr; }
    [data-v='b'] .asks .card span { grid-column: 2; }
    [data-v='b'] .trac { gap: calc(var(--u) * 1.6); }
    [data-v='b'] .card .n { font-size: calc(var(--u) * 2.1); }
    [data-v='b'] .tiles .card { padding: calc(var(--u) * 0.7) 0; }
    [data-v='b'] .bar { right: calc(var(--u) * 3.2); bottom: calc(var(--safe-bottom) + var(--u) * 3); }
  }

  /* ---- c: a keynote. Centred, one thought a slide, columns on hairlines, the colonnade faint behind ---- */
  [data-v='c'] .bg i:nth-child(n + 2) { display: none; }
  [data-v='c'] .bg i:nth-child(1) { left: 50%; top: auto; bottom: -78vmax; margin-left: -55vmax; opacity: 0.4; }
  [data-v='c'] .wm { display: block; position: absolute; left: 50%; top: 46%; color: var(--text); opacity: 0.045; transform: translate(-50%, -50%); }
  [data-v='c'] .wm :global(svg) { display: block; width: 92vmin; height: auto; }
  [data-v='c'] .s { align-items: center; text-align: center; }
  [data-v='c'] :is(.eye, .foot) { justify-content: center; }
  [data-v='c'] header { justify-items: center; }
  [data-v='c'] .cover h1 { font-size: calc(var(--h1) * 1.12); }
  [data-v='c'] :is(h1, h2) em { color: var(--accent-text); font-weight: 700; }
  [data-v='c'] h1 .mark { justify-content: center; }
  [data-v='c'] .lead { margin-inline: auto; }
  [data-v='c'] .grid { gap: 0; width: 100%; }
  [data-v='c'] .card { align-items: center; padding: calc(var(--u) * 1.6) calc(var(--u) * 2); border-radius: 0; background: none; box-shadow: none; border-left: 1px solid var(--line-2); }
  [data-v='c'] .g3 .card:nth-child(3n + 1), [data-v='c'] .tiles .card:first-child, [data-v='c'] .asks .card:first-child { border-left: 0; }
  [data-v='c'] .g3 { row-gap: calc(var(--u) * 2.4); }
  [data-v='c'] .asks { grid-template-columns: repeat(4, 1fr); }
  [data-v='c'] .asks .card { padding: calc(var(--u) * 2) calc(var(--u) * 1.6); }
  [data-v='c'] .asks strong { font-size: calc(var(--body) * 1.5); }
  [data-v='c'] .asks .ix { font: var(--fw-light) calc(var(--u) * 5.4)/1 var(--font-display); letter-spacing: -0.04em; color: var(--text); }
  [data-v='c'] .trac { grid-template-columns: 1fr; width: 100%; gap: calc(var(--u) * 2.4); }
  [data-v='c'] .hero { padding: 0; border: 0; overflow: visible; }
  [data-v='c'] .big { font-size: calc(var(--big) * 1.5); }
  [data-v='c'] .hero span { font-size: var(--lead); }
  [data-v='c'] :is(.spark, small) { display: none; }
  [data-v='c'] .tiles { grid-template-columns: repeat(6, 1fr); }
  [data-v='c'] .card .n { font-size: calc(var(--u) * 3.4); }
  [data-v='c'] .built { grid-template-columns: 1fr; justify-items: center; gap: calc(var(--u) * 2.6); width: 100%; }
  [data-v='c'] .built > div:first-child { display: contents; }
  [data-v='c'] .phones { order: 1; }
  [data-v='c'] .phones img { height: calc(var(--u) * 25); }
  [data-v='c'] .pts { order: 2; display: flex; flex-wrap: wrap; justify-content: center; gap: calc(var(--u) * 0.8) calc(var(--u) * 2.6); max-width: calc(var(--u) * 84); font-size: var(--body); }
  [data-v='c'] .pts li { max-width: none; }
  [data-v='c'] .bar { left: calc(var(--u) * 3); right: calc(var(--u) * 3); bottom: calc(var(--safe-bottom) + var(--u) * 2); transform: none; padding: 0; height: var(--ctl-s); }
  [data-v='c'] .dots { flex: 1; }
  [data-v='c'] .dots i { flex: 1; width: auto; height: 3px; background: var(--fill-2); opacity: 1; }
  [data-v='c'] .dots i:is(.on, .done) { width: auto; background: var(--text); }
  [data-v='c'] .num { display: none; }
  @media (max-aspect-ratio: 1/1) {
    [data-v='c'] .s { justify-content: center; }
    [data-v='c'] .g3 { row-gap: var(--u); }
    [data-v='c'] .g3 .card { padding: var(--u) calc(var(--u) * 1.2); }
    [data-v='c'] .g3 .card:nth-child(3n + 1) { border-left: 1px solid var(--line-2); }
    [data-v='c'] .g3 .card:nth-child(2n + 1) { border-left: 0; }
    [data-v='c'] .asks { grid-template-columns: 1fr; }
    [data-v='c'] .asks .card { flex-direction: column; padding: calc(var(--u) * 1.3) 0; border-left: 0; border-top: 1px solid var(--line-2); }
    [data-v='c'] .asks .card:first-child { border-top: 0; }
    [data-v='c'] .asks .ix { font-size: calc(var(--u) * 3); margin: 0; }
    [data-v='c'] .big { font-size: calc(var(--big) * 1.25); }
    [data-v='c'] .tiles { grid-template-columns: repeat(3, 1fr); row-gap: calc(var(--u) * 1.6); }
    [data-v='c'] .tiles .card { padding: 0 calc(var(--u) * 0.6); }
    [data-v='c'] .tiles .card:nth-child(4) { border-left: 0; }
    [data-v='c'] .card .n { font-size: calc(var(--u) * 2.6); }
    [data-v='c'] .phones img { height: calc(var(--u) * 21); }
    [data-v='c'] .pts { gap: calc(var(--u) * 0.6); flex-direction: column; align-items: center; }
    [data-v='c'] .pts li::before { display: none; }
  }
</style>
