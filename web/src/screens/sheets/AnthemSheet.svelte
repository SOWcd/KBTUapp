<script lang="ts">
  // The old lyric page and its four drifting lights, with the chosen ring around the emblem. On Play the same ring
  // and emblem shrink into the language chip, leaving the middle to the words. In the tail they open into the award.
  // The audio and the award's rule live outside the sheet (lib/state/anthemPlayer.ts): the song stops as the sheet
  // leaves, unless it is sent to the background (the small button right of the play: the sheet closes, the song goes on
  // and the capsule shows it; a tap there opens the sheet again).
  // After the last line (the instrumental tail, ~15 s) the ring comes down to the middle of the page and opens into the
  // rays of a glory, and the award comes up inside it: its coin, grey at first and taking its colours and its light as
  // the end comes, the time left to it right under it; no award to wait for (it is mine already, or this play skipped
  // something): the coin as it stands, its name and what it is for.
  // Playing, the words follow the song (lib/lyrics.ts, the times in lib/i18n/anthem.ts), as Apple Music's lyrics: the
  // line being sung stays in the middle, bright and a little larger, its words lit one by one (the one being sung
  // filling from the left; the clock read each frame while it plays), the lines around it dimmer and softer the further they are; the
  // page glides to each new line a moment before it is sung (one spring from rest, the lines below a beat later);
  // while only the music plays, three breathing dots where the next line comes. The verse's language stands by the
  // small ring at the top. A hand scrolling the page wins for 3 s; a tap on any line plays from there.
  import { onMount, untrack } from 'svelte';
  import { MediaQuery } from 'svelte/reactivity';
  import { fade } from 'svelte/transition';
  import Music from '@lucide/svelte/icons/music';
  import Play from '@lucide/svelte/icons/play';
  import Pause from '@lucide/svelte/icons/pause';
  import Repeat from '@lucide/svelte/icons/repeat';
  import PictureInPicture2 from '@lucide/svelte/icons/picture-in-picture-2';
  import { close, overlays, type Overlay } from '../../lib/state/ui.svelte';
  import { power } from '../../lib/state/power.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { theme } from '../../lib/state/theme.svelte';
  import { anthem } from '../../lib/state/anthem.svelte';
  import { anthemLoop, anthemOwned, anthemPause, anthemSeek, anthemStop, anthemTime, anthemToggle } from '../../lib/state/anthemPlayer';
  import Medallion from '../../ui/Medallion.svelte';
  import { t, LANG_FULL } from '../../lib/i18n/index.svelte';
  import { ANTHEM, SUNG } from '../../lib/i18n/anthem';
  import { buildRing, SUNG_TO, type Ring } from './anthemRing';
  import { GAP, lineLen, lyricAt, wordAt } from '../../lib/lyrics';
  import Sheet from '../../ui/Sheet.svelte';
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import { glass } from '../../ui/glass';

  let { overlay }: { overlay: Overlay } = $props();
  let held = $state(false), drag = $state(0); // the scrubber under a finger shows the finger's place, not the song's
  const on = $derived(anthem.on), dur = $derived(anthem.dur), cur = $derived(held ? drag : anthem.cur);
  let track: HTMLSpanElement, bar: HTMLElement, words: HTMLDivElement, coin = $state<HTMLSpanElement>(), canvas = $state<HTMLCanvasElement>();
  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

  // reduced motion, power saving: the ring is a still engraving and a word lights whole; so it is without WebGL (flat)
  const less = new MediaQuery('prefers-reduced-motion: reduce');
  const still = $derived(less.current || power.lite);
  // The original palette is intentional here. This one switch makes all four lights white for the owner's review.
  const WHITE_LIGHTS = false;
  let visible = $state(!document.hidden), resting = $state(false);
  // in sight: nothing over it (the award's own moment, a sheet) and not on its way out
  const seen = $derived(visible && !overlay.closing && !overlays.some((o) => o.id > overlay.id && !o.closing));
  let flat = $state(false), ring: Ring | null = null, build: ReturnType<typeof buildRing> = null;
  // the song moves the page itself: playing, in sight, with motion
  const live = $derived(on && seen && !still && !flat);

  // One frame loop. While it plays the clock is read each frame (timeupdate comes ~4 times a second: a word would fill
  // in steps), and the frame touches no state: sync() writes CSS variables and a word's class straight to the page (a
  // Svelte state per frame re-ran the whole sheet's template every frame); reduced motion: words light whole,
  // timeupdate is enough. Waiting, the ring draws every other frame and rests after REST. Pausing settles it within
  // a few seconds; the lights and dots stop immediately. Covered or hidden, no animation runs.
  const IDLE = 0.45, REST = 30_000;
  let raf = 0, restAt = 0, restTimer = 0, skip = false;
  function tick(now: number) {
    raf = 0;
    if (still || !seen || flat) return;
    // the program is built off the page while the sheet opens, and taken the frame it is ready
    if (build?.done()) { ring = build.make(); build = null; flat = !ring; }
    const t = held ? drag : anthemTime();
    if (anthem.on && !held) { sync(t); bar.style.setProperty('--p', String(t / dur)); }
    let more = anthem.on || !!build;
    if (ring && (anthem.on || (skip = !skip))) more = ring.draw(now, t, dur, anthem.on ? 1 : now < restAt ? IDLE : 0, theme.current === 'light') || more;
    else if (ring) more = true;
    if (anthem.on) ring?.pace(now);
    if (more) raf = requestAnimationFrame(tick);
  }
  /** Before Play, a touch wakes the screen. A pause only lets the ring settle, never starts another idle cycle. */
  function wake() {
    clearTimeout(restTimer);
    cancelAnimationFrame(raf); raf = 0;
    if (!seen || still || flat) return;
    resting = false;
    const wait = synced ? 800 : REST;
    restAt = performance.now() + wait;
    if (!on) restTimer = window.setTimeout(() => { resting = true; }, wait);
    raf = requestAnimationFrame(tick);
  }

  $effect(() => {
    const c = canvas;
    if (!c) return;
    const make = () => { build = buildRing(c); flat = !build; untrack(wake); };
    // the phone took the graphics away (another app needed them): the engraving, until it gives them back
    const lost = (e: Event) => { e.preventDefault(); ring = build = null; flat = true; };
    c.addEventListener('webglcontextlost', lost);
    c.addEventListener('webglcontextrestored', make);
    make();
    return () => {
      ring = build = null;
      c.removeEventListener('webglcontextlost', lost); c.removeEventListener('webglcontextrestored', make);
      c.getContext('webgl')?.getExtension('WEBGL_lose_context')?.loseContext(); // freed now, not when memory is next swept
    };
  });
  $effect(() => { void [on, seen, still, flat, theme.current, held]; untrack(wake); });
  // paused, sought, covered or reduced motion: the song's own events move the words
  $effect(() => { const c = cur; untrack(() => { if (!live) sync(c); }); });

  const toggle = anthemToggle;
  // the scrubber: a finger anywhere on it (iOS's own range input moves by its thumb only), the arrows ±5 s
  function scrub(e: PointerEvent) {
    const r = track.getBoundingClientRect();
    drag = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * dur;
    sync(drag); wake();
  }
  function seek(s: number) { anthemSeek(s); sync(anthem.cur); wake(); }
  const letGo = () => { if (held) { held = false; seek(drag); } };
  const STEP: Record<string, number> = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5 };

  // the times are the voice's own (aligned, lib/i18n/anthem.ts) and the clock is read each frame: the words run only
  // LEAD ahead, as the eye reads
  const LEAD = 0.1;
  // the page starts gliding GLIDE ahead of the next line's first word, so the line arrives as it is sung (Apple Music's
  // feel); moving on with the word itself put most of the glide after the word had begun
  const GLIDE = 0.3;
  const starts = SUNG.map((l) => l.t ?? 0), ends = SUNG.map((l) => l.end), len = lineLen(starts);
  const PARTS = [...ANTHEM.map((p) => p.lines[0].t!), SUNG_TO]; // the scrubber's cuts: each verse and chorus, the tail
  // brushed metal across each bar of the emblem: [place, how solid] of the theme's own ink
  const METAL = [[0, 0.6], [0.2, 1], [0.44, 0.92], [0.61, 0.65], [0.84, 1], [1, 0.73]];
  const synced = $derived(on || cur > 0);
  const ambient = $derived(seen && !still && !flat && (on || (!synced && !resting)));
  const langOf = ANTHEM.flatMap((p) => p.lines.filter((l) => l.i >= 0).map(() => p.lang));
  // the line being sung and, in a pause, the next one: states, so they change only when the song moves on to another
  let lit = $state(-1), gapAt = $state(-1), aim = $state(-1); // aim: the line the page centres (GLIDE ahead)
  // the tail: from a moment after the last line's end to the song's; `left`: whole seconds to the end (a state: it
  // changes once a second); how far through it, --c on the coin, each frame
  const TAIL = SUNG_TO + 0.8;
  let tail = $state(false), left = $state(0);

  // count: an award is coming (a student's fair play, not his yet); has: it is his
  const has = $derived(anthemOwned()), count = $derived(!has && anthem.fair && !!session.me?.student);

  // where the song is at t: the line lit, or a pause before line `gapAt`; in the lit line the word being sung (.on, --f
  // its fill) and the ones before it (.sung). Each frame while it plays, so: no state but the two lines (they change
  // once a line), the words' classes and fills written straight to the page
  let shown: HTMLElement[] = [], shownLine = -1, shownWord = -1;
  function sync(t = cur) {
    const p = synced ? lyricAt(starts, ends, t + LEAD, dur, len) : { line: -1, next: -1, p: 0 };
    const end = synced && t >= TAIL;
    if (end !== tail) tail = end;
    if (end) {
      const s = Math.max(0, Math.ceil(dur - t));
      if (s !== left) left = s;
      coin?.style.setProperty('--c', Math.min(1, (t - TAIL) / Math.max(1, dur - TAIL)).toFixed(3));
    }
    lit = p.line; gapAt = p.next;
    const q = synced ? lyricAt(starts, ends, t + GLIDE, dur, len) : p;
    // a moment between two lines too short for the dots, or past the last: the line just sung stays the one (with none,
    // every line brightened for that moment)
    aim = q.line >= 0 ? q.line : q.next >= 0 || !synced ? q.next : starts.filter((s) => s <= t + GLIDE).length - 1;
    if (p.next >= 0) words?.querySelector<HTMLElement>('.dots')?.style.setProperty('--g', String(p.p));
    let w = -1, f = 0;
    if (p.line >= 0) {
      const i = p.line, next = (starts[i + 1] ?? dur) - starts[i];
      ({ w, f } = wordAt(SUNG[i].o, t + LEAD - starts[i], Math.min(ends[i] != null ? ends[i]! - starts[i] : next > GAP ? len : next, next), SUNG[i].e));
    }
    // a word filled to the end is sung: the line's last one too, so the line leaves lit whole (as .on it dropped to the
    // dim under-colour the moment the line moved on, its lit copy gone)
    if (f >= 1) { w++; f = 0; }
    if (p.line !== shownLine || w !== shownWord) {
      for (const el of shown) el.classList.remove('sung', 'on');
      shown = p.line >= 0 ? [...(words?.querySelectorAll<HTMLElement>(`.ln[data-i="${p.line}"] .w`) ?? [])] : [];
      shown.forEach((el, k) => { if (k < w) el.classList.add('sung'); else if (k === w) el.classList.add('on'); });
      shownLine = p.line; shownWord = w;
    }
    shown[w]?.style.setProperty('--f', f.toFixed(3));
  }
  // playing starts or the length comes in: the words catch up at once (not only on the next frame)
  $effect(() => { void [synced, dur, coin]; untrack(() => sync(held ? drag : anthemTime())); });
  // the award given: the rays leap, its coin settles, a soft light crossing it once (its own moment comes over the sheet right after)
  $effect(() => {
    if (!anthem.won || !coin || still || flat || !untrack(() => seen)) return;
    ring?.flare(); untrack(wake);
    coin.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.07)', offset: 0.35 }, { transform: 'scale(1)' }], { duration: 900, easing: 'cubic-bezier(.3, 0, .15, 1)' });
    coin.querySelector('.glint')?.animate([{ transform: 'translateX(-130%) skewX(-18deg)', opacity: 0 }, { opacity: 0.5, offset: 0.4 }, { transform: 'translateX(130%) skewX(-18deg)', opacity: 0 }], { duration: 1100, easing: 'ease-in-out' });
  });

  // the line being sung (or, in a pause, the next one) stays in the middle while the song plays; a hand
  // scrolling the page wins for 3 s, then it comes back.
  // The glide (FLIP): the page jumps to its new place at once and every line in sight starts back where it was, then
  // slides home with one CSS transition of `translate` (the compositor's, one per line, the lines after the sung one a
  // beat later, as Apple Music's); scrollTo's own smooth scroll ran on the main thread and stuttered on iPhone.
  // A line still gliding starts from where it is (its live translate added), so a quick change never snaps
  let userAt = 0, back = 0, free = $state(false);
  const focus = $derived(aim);
  const lang = $derived(focus >= 0 ? langOf[focus] : null);
  // the chip names the verse's language alone (the capsule above already says whose anthem); leaving, it keeps its word
  let lastLang = langOf[0];
  const chipLang = $derived(lang ? (lastLang = lang) : lastLang);
  const yOf = (x: HTMLElement) => { const v = getComputedStyle(x).translate; return v === 'none' ? 0 : parseFloat(v.split(' ')[1] ?? '0') || 0; };
  function follow(i: number) {
    const el = words.querySelector(`.ln[data-i="${i}"]`), box = words.parentElement; // the line, not its pause's dots
    if (!el || !box || performance.now() - userAt < 3000) return;
    const r = el.getBoundingClientRect(), b = box.getBoundingClientRect(), was = box.scrollTop;
    // (the page runs on under the controls: --foot-h, ui/Sheet)
    const css = getComputedStyle(box);
    const room = box.clientHeight - (parseFloat(css.getPropertyValue('--foot-h')) || 0);
    const head = parseFloat(css.paddingTop) || 0;
    const top = Math.max(0, was + r.top - b.top - head - (room - head - r.height) * 0.45);
    if (Math.abs(top - was) < 1) return;
    if (still || flat || Math.abs(top - was) > box.clientHeight) { box.scrollTop = top; return; } // far (a jump back): no glide
    const near = [...words.querySelectorAll<HTMLElement>('.fl')].filter((x) => { const q = x.getBoundingClientRect(); return q.bottom > b.top - 40 && q.top < b.bottom + 40; });
    const now = near.map(yOf);
    box.scrollTop = top;
    const d = box.scrollTop - was;
    words.classList.add('snap');
    near.forEach((x, n) => {
      const k = Number(x.dataset.i ?? -1) - i;
      x.style.setProperty('--lag', `${Math.min(4, Math.max(0, k)) * 40}ms`);
      x.style.translate = `0 ${d + now[n]}px`;
    });
    void words.offsetHeight; // the start is laid down, then it slides
    words.classList.remove('snap');
    for (const x of near) x.style.translate = '';
  }
  $effect(() => { const f = focus; if (f >= 0 && on && seen) untrack(() => follow(f)); });

  // a tap on a line plays from it
  function jump(i: number) {
    userAt = 0;
    seek(starts[i] - LEAD);
    if (!anthem.on) toggle();
  }

  // to the background: the sheet goes, the song stays (the capsule's live status, App.svelte)
  let kept = false;
  function away() { kept = anthem.bg = true; close(overlay.id); }
  $effect(() => { if (overlay.closing && !kept) anthemPause(); });
  onMount(() => {
    anthem.bg = false; // opened again from the capsule: the sheet has it now
    const box = words.parentElement!;
    box.parentElement!.dataset.anthem = ''; // the sheet, for the CSS below (:has() is too new for iOS 15)
    // This full surface must not dim the exposed top band before its opening reaches it. Only its own scrim changes;
    // the shared sheet still owns the opening and Back, and the native header keeps the same theme ground throughout.
    const scrim = box.parentElement!.previousElementSibling;
    if (scrim instanceof HTMLElement && scrim.classList.contains('scrim')) scrim.style.background = 'transparent';
    const visibility = () => { visible = !document.hidden; };
    // while a hand scrolls, every line is bright enough to read; 3 s after it lets go, the song takes the page back
    const hand = () => { userAt = performance.now(); free = true; clearTimeout(back); back = window.setTimeout(() => { free = false; if (on && seen) follow(focus); }, 3100); };
    box.addEventListener('touchmove', hand, { passive: true });
    box.addEventListener('wheel', hand, { passive: true });
    box.parentElement!.addEventListener('pointerdown', wake, { passive: true });
    document.addEventListener('visibilitychange', visibility);
    return () => {
      clearTimeout(back); clearTimeout(restTimer); cancelAnimationFrame(raf);
      box.removeEventListener('touchmove', hand); box.removeEventListener('wheel', hand);
      box.parentElement!.removeEventListener('pointerdown', wake);
      document.removeEventListener('visibilitychange', visibility);
      if (!kept) anthemStop();
    };
  });
</script>

<Sheet {overlay} full title={t('anthem.title')} icon={Music}>
  <div class="words" class:synced class:free class:tail class:calm={still || flat} class:asleep={!live} bind:this={words}>
    <header class="hd fl" class:gone={synced}>
      <h2 class="t-h2">{t('anthem.title')}</h2>
      <p class="sub">{LANG_FULL.kk} · {LANG_FULL.en} · {LANG_FULL.ru}</p>
    </header>
    {#each ANTHEM as part, i (i)}
      <div class="part" lang={part.lang}>
        {#each part.lines as line (line)}
          {#if line.i >= 0}
            {#if line.i === gapAt}<span class="dots fl" data-i={line.i} aria-hidden="true" transition:fade={{ duration: 320 }}><i style:--k={0}></i><i style:--k={1}></i><i style:--k={2}></i></span>{/if}
            {@const d = focus >= 0 ? Math.min(4, Math.abs(line.i - focus)) : 1}
            <button class="ln fl" class:now={line.i === lit} data-i={line.i} aria-current={line.i === lit || undefined}
                    style:--d={d} onclick={() => jump(line.i)}
                    >{#each line.w as w, k (k)}{k ? ' ' : ''}<span class="w">{w}<span class="lit" aria-hidden="true">{w}</span></span>{/each}</button>
          {/if}
        {/each}
      </div>
    {/each}
  </div>
  {#snippet footer()}
    <!-- all in the footer, not the words: the page's scroll fade (a mask) would clip them to the words' box.
         The light behind the page. Then the ring and what stands in it: the emblem; in the tail both come down to the
         middle (.lift) and the award's coin stands in the emblem's place (grey under, its colours and its light coming up
         with --c), its words right under them -->
    <div class="aura" class:en={lang === 'en'} class:ru={lang === 'ru'} class:asleep={!ambient}
      style:--light={WHITE_LIGHTS ? 'white' : undefined} style:--prog={cur / dur} aria-hidden="true"><i></i><i></i><i></i><i></i></div>
    <div class="chiprow" class:calm={still || flat} aria-hidden="true"><span class="chip" class:shown={synced && !tail}>
      {#key chipLang}<b in:fade={{ duration: still || flat ? 0 : 320 }}>{LANG_FULL[chipLang]}</b>{/key}
    </span></div>
    <div class="lift" class:compact={synced && !tail} class:calm={still || flat} class:tail class:count class:has>
      <div class="stage" aria-hidden="true">
        {#if still || flat}
          <svg class="etch" class:late={!still} viewBox="-160 -128 320 256">
            {#each { length: 54 } as _, i (i)}{@const a = (i * Math.PI) / 27}{@const x = Math.cos(a)}{@const y = Math.sin(a)}<path d="M-110 -8C-104 -67 8 -97 69 -71S130 30 65 63S-118 89 -110 -8Z" transform="rotate({22 * y - 14}) scale({1 + 0.15 * x} {1 - 0.2 * x})" opacity={0.34 + 0.25 * y} />{/each}
          </svg>
        {/if}
        {#if !still}<canvas width="640" height="512" class:flat bind:this={canvas}></canvas>{/if}
        <span class="mark"><svg class="defs"><linearGradient id="anthem-metal" x2=".85" y2="1">{#each METAL as [at, o] (at)}<stop offset={at} stop-opacity={o} />{/each}</linearGradient></svg><KbtuMark size={65} /></span>
        <span class="coin" bind:this={coin}><i class="halo"></i><span class="grey"><Medallion code="anthem" size={132} off /></span><span class="col"><Medallion code="anthem" size={132} off /></span><span class="clip"><i class="glint"></i></span></span>
      </div>
      <div class="fin" class:shown={tail} aria-hidden={!tail}>
        {#if count}
          <p class="cap">{t('anthem.in')}</p>
          <p class="big num" aria-live="off">{clock(left)}</p>
        {:else}
          <p class="name">{t('ach.anthem.name')}</p>
          <p class="cap how">{t('ach.anthem.how')}</p>
        {/if}
      </div>
    </div>
    <!-- the scrubber across, then repeat · play, the play in the middle -->
    <div class="player" class:calm={still || flat} class:asleep={!seen}>
      <div class="seek" class:held role="slider" tabindex="0" aria-label={t('anthem.title')} aria-valuemin={0} aria-valuemax={Math.floor(dur)}
           aria-valuenow={Math.floor(cur)} aria-valuetext="{clock(cur)} / {clock(dur)}"
           onpointerdown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); scrub(e); held = true; }}
           onpointermove={(e) => { if (held) scrub(e); }} onpointerup={letGo} onpointercancel={letGo}
           onkeydown={(e) => { const d = STEP[e.key]; if (d) { e.preventDefault(); seek(cur + d); } }}>
        <span class="bar" bind:this={bar} style:--p={cur / dur}><span class="track" bind:this={track}><i class="fill"></i>{#each PARTS as s (s)}<i class="cut" style:left="{(s / dur) * 100}%"></i>{/each}</span><b class="knob"></b></span>
        <span class="times num"><span>{clock(cur)}</span><span>−{clock(Math.floor(dur) - Math.floor(cur))}</span></span>
      </div>
      <div class="ctl">
        <button class="rnd glass glass-pill" use:glass class:on={anthem.repeat} onclick={anthemLoop} aria-pressed={anthem.repeat} aria-label={t('anthem.repeat')}><Repeat size={20} /></button>
        <button class="play glass glass-pill" use:glass class:off={!on} class:busy={on && anthem.waiting} onclick={toggle} aria-label={on ? t('anthem.pause') : t('anthem.play')} aria-busy={on && anthem.waiting}>
          {#if on}<Pause size={30} fill="currentColor" />{:else}<Play size={30} fill="currentColor" />{/if}
        </button>
        <button class="rnd glass glass-pill" use:glass disabled={!on} onclick={away} aria-label={t('anthem.bg')}><PictureInPicture2 size={20} /></button>
      </div>
    </div>
  {/snippet}
</Sheet>

<style>
  /* Full ground through the status band: a tall sheet left its scrim grey below the native light header. The lights
     begin below that band, so both sides of its boundary are exactly --bg. The body's box stays put on Play: only
     the ring and the old lyric spring move, no animated height or margin and no second scroll after a resize. */
  :global(.sheet.full[data-anthem]) { --sheet: var(--bg); --stage: min(29vh, 240px); --shrink: 0.18; --anthem-top: calc(var(--head-bottom) + 12px); background: var(--bg); }
  @media (max-height: 710px) { :global(.sheet.full[data-anthem]) { --stage: 144px; --shrink: 0.3; } }
  @media (max-height: 490px) { :global(.sheet.full[data-anthem]) { --stage: 112px; --shrink: 0.39; } }
  :global(.sheet.full[data-anthem] > .body) { padding-top: calc(var(--anthem-top) + 48px);
    --edge: linear-gradient(transparent var(--anthem-top), black calc(var(--anthem-top) + 48px), black calc(100% - var(--foot-h, 0px) - 36px), transparent calc(100% - var(--foot-h, 0px)));
    -webkit-mask-image: var(--edge); mask-image: var(--edge); }
  .words { padding-top: max(0px, calc(var(--stage) - 62px)); }
  /* The original four lights and their original paths, periods and verse opacities. No live blur: their softness is
     painted once, only transform and opacity move. The footer gives up its layer so this lies under the words. */
  :global(.sheet[data-anthem] > .foot) { z-index: auto; }
  div.aura { position: fixed; inset: var(--head-bottom) 0 0; z-index: -1; overflow: hidden; pointer-events: none;
    -webkit-mask-image: linear-gradient(transparent, black 100px); mask-image: linear-gradient(transparent, black 100px); }
  .aura i { position: absolute; width: 130vw; height: 130vw; max-width: 720px; max-height: 720px; border-radius: 50%; opacity: 0.55; will-change: transform;
    background: radial-gradient(closest-side, var(--light, var(--c)), transparent); animation: drift 26s ease-in-out infinite alternate; transition: opacity 2.4s var(--ease); }
  .aura i:nth-child(1) { left: -55%; top: -25%; --c: var(--accent); }
  .aura i:nth-child(2) { right: -60%; top: 10%; --c: var(--accent-2); animation-duration: 31s; animation-delay: -9s; }
  .aura i:nth-child(3) { left: -35%; bottom: -45%; --c: var(--tile-pink); opacity: calc(0.14 + 0.3 * var(--prog, 0)); animation-duration: 37s; animation-delay: -17s; }
  .aura i:nth-child(4) { right: -45%; bottom: -30%; --c: var(--tile-teal); opacity: 0; animation-duration: 29s; animation-delay: -5s; }
  .aura.en i:nth-child(4) { opacity: 0.32; }
  .aura.ru i:nth-child(3) { opacity: 0.5; }
  .aura::after { content: ''; position: absolute; inset: 0; opacity: 0.07;
    background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix type='saturate' values='0'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>"); }
  @keyframes drift { 33% { transform: translate(18vw, 10vh) scale(1.15); } 66% { transform: translate(-8vw, 22vh) scale(0.9); } 100% { transform: translate(10vw, -6vh) scale(1.05); } }
  :global(html[data-theme='light']) .aura i { opacity: 0.6; }
  :global(html[data-theme='light']) .aura i:nth-child(3) { opacity: calc(0.18 + 0.3 * var(--prog, 0)); }
  :global(html[data-theme='light']) .aura i:nth-child(4) { opacity: 0; }
  :global(html[data-theme='light']) .aura.en i:nth-child(4) { opacity: 0.4; }
  :global(html[data-theme='light']) .aura::after { opacity: 0.05; }
  .aura.asleep i { animation-play-state: paused; transition: none; }
  .aura:not(.en) i:nth-child(4) { animation-play-state: paused; }
  :global(html.lowfx) .aura i { animation: none; }
  @media (prefers-reduced-motion: reduce) { .aura i { animation: none; } }

  /* fixed: to the sheet (its transform holds it), so it neither scrolls nor takes room in the footer. .lift is the
     room between the top and the controls: a share of its own height is a share of that room, so in the tail the ring,
     the coin and the award's words come down to its middle as one thing, by one transform */
  div.lift { position: fixed; inset: var(--anthem-top) 0 var(--foot-h, 0px); color: var(--text); pointer-events: none; transition: transform 1.8s var(--ease-spring); }
  .lift.tail { transform: translateY(calc(50% - var(--stage) * 0.54 - 56px)); }
  .stage { position: relative; height: var(--stage); transition: transform 1.8s var(--ease-spring); }
  .compact .stage { transform: translate(-38px, calc(20px - var(--stage) / 2)) scale(var(--shrink)); transition: transform 800ms var(--ease-spring); }
  .lift.calm, .calm .stage { transition: none; }
  .stage > * { position: absolute; inset: 0; margin: auto; }
  .stage canvas, .etch { width: calc(var(--stage) * 1.25); height: 100%; left: 50%; right: auto; margin: 0 0 0 calc(var(--stage) * -0.625); } /* (wider than a narrow screen) */
  /* the canvas has no fade of its own: the ring comes by its own clock, from its first frame (anthemRing.ts); the
     engraving that takes a lost ring's place does, the still screen's comes with the sheet */
  .stage .flat { visibility: hidden; }
  .etch { fill: none; stroke: currentColor; stroke-width: 0.75; stroke-dasharray: 0.8 2.2; }
  .etch.late { animation: come 700ms var(--ease) backwards; }
  @keyframes come { from { opacity: 0; } }
  .mark { width: calc(var(--stage) * 0.257); height: 22%; transition: opacity 700ms var(--ease), transform 900ms var(--ease); }
  .mark > :global(svg:not(.defs)) { display: block; width: 100%; height: 100%; overflow: visible; }
  .mark :global(:is(g, path)) { fill: url(#anthem-metal); }
  .defs { position: absolute; width: 0; height: 0; }
  .defs stop { stop-color: currentColor; }
  /* the tail: the glory grows a little and the award stands in the emblem's place */
  .tail .stage { transform: scale(1.3); }
  .tail .mark { opacity: 0; transform: scale(1.3); }

  /* the glide (follow): `translate` slides home, the lines after the sung one a beat later (--lag); .snap lays the start
     down without it. The scale and the fade move with it, on the same curve: a spring from rest (critically
     damped, 1-(1+wt)e^-wt): it eases in and settles long, where the old ease-out started at 4.5x its mean speed and read
     as a kick at every line (measured, Nov 2); old WebViews without linear(): a curve that also starts at rest */
  .words { --glide: cubic-bezier(.3, 0, .15, 1); }
  @supports (transition-timing-function: linear(0, 1)) {
    .words { --glide: linear(0, 0.022 3%, 0.075 6%, 0.173 10%, 0.283 14%, 0.417 19%, 0.559 25%, 0.692 32%, 0.801 40%, 0.888 50%, 0.939 60%, 0.971 72%, 0.987 85%, 1); }
  }
  /* only what the compositor moves: a colour in a transition repainted every line each frame on the main thread */
  .fl { transition: opacity 650ms var(--glide), transform 800ms var(--glide), translate 800ms var(--glide) var(--lag, 0ms); }
  .words:global(.snap) .fl { transition-property: opacity, transform; }

  /* the title, the languages; playing, they leave upwards */
  .hd { display: flex; flex-direction: column; align-items: center; gap: 8px; margin: 26px 0 24px; text-align: center; transform-origin: 50% 0; }
  .hd.gone { opacity: 0; transform: translateY(-24px) scale(0.5); }
  .sub { font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }

  /* the words, centred, one flow; a part (a verse, a chorus) a little apart from the next */
  .part { margin-bottom: 22px; }
  .ln { position: relative; display: block; width: 100%; padding: 3px 0; text-align: center; text-wrap: balance; color: var(--text);
    font: 700 calc(var(--fs-card) * 1.3)/1.32 var(--font-text); letter-spacing: -0.016em; transform-origin: 50% 50%; }
  /* playing: the line being sung bright and at its full size, the others dimmer the further they are (--d, 0..4 lines
     away) and, from two away, softer: their glyphs drawn as their own shadow (a filter: blur left hairlines at its edges
     on iPhone, Nov 2), with no transition (a blur in one repainted every soft line each frame). A hand on the page and
     power saving: all sharp. Room below, so the last line too comes to its place */
  .words.synced { padding-bottom: 46vh; }
  .synced .ln { opacity: calc(0.46 - 0.08 * var(--d)); transform: scale(calc(1 - 0.014 * var(--d))); }
  .synced.free .ln { opacity: 0.85; transform: none; }
  .synced:not(.free):not(.calm) .ln:not(.now) { color: transparent; text-shadow: 0 0 calc(max(0, var(--d) - 1) * 1.8px) var(--text); }
  /* the sung line on a layer of its own: its word repainted each frame redraws that line alone */
  .synced .ln.now { opacity: 1; transform: scale(1.04); will-change: transform; }
  .words.calm .ln, .words.calm .hd { transform: none; transition: none; }
  .words.calm .ln { opacity: 0.85; }
  .words.calm .ln.now { opacity: 1; }
  /* word by word in the line being sung: the words to come dim, the sung ones lit, the one being sung lit from the left
     by a lit copy over it, clipped (--f, 0..1): only glyphs ever show, no box, mask or layer of its own (a masked,
     composited copy left violet seams at its edges on iPhone, Nov 2). At --f 1 the copy covers the word, so it hands
     over to .sung without a step */
  .w { position: relative; display: inline-block; white-space: nowrap; }
  .lit { display: none; }
  .ln.now .w { color: var(--text-3); }
  .ln.now .w:global(.sung) { color: var(--text); }
  .ln.now .w:global(.on) .lit { display: block; position: absolute; inset: 0; color: var(--text); text-align: left; pointer-events: none;
    -webkit-clip-path: inset(-0.3em calc((1 - var(--f, 0)) * 100%) -0.3em -0.3em); clip-path: inset(-0.3em calc((1 - var(--f, 0)) * 100%) -0.3em -0.3em); }
  /* the dark: the sung words glow a little, as lit (light: a dark halo would read as dirt) */
  :global(html:not([data-theme='light'])) .ln.now .w:global(.sung), :global(html:not([data-theme='light'])) .ln.now .w:global(.on) .lit { text-shadow: 0 0 14px var(--text-3); }
  .words.calm .ln.now .w:global(.on) { color: var(--text); }
  .words.calm .ln.now .w:global(.on) .lit { display: none; }
  /* while only the music plays: three dots where the next line comes, one lighting after another as the pause goes
     (--g, set by sync), breathing; no height of their own, nothing moves */
  .dots { position: relative; display: flex; justify-content: center; gap: 8px; height: 0; top: -14px; }
  .dots i { width: 9px; height: 9px; border-radius: 50%; background: var(--text); animation: breathe 2.4s ease-in-out infinite;
    opacity: calc(0.25 + 0.75 * clamp(0, var(--g, 0) * 3 - var(--k), 1)); transition: opacity 250ms linear; }
  .dots i:nth-child(2) { animation-delay: 0.2s; } .dots i:nth-child(3) { animation-delay: 0.4s; }
  .words.asleep .dots i { animation-play-state: paused; }
  .words.calm .dots i { transition: none; }
  @keyframes breathe { 50% { transform: scale(1.22); } }
  :global(html.lowfx) .dots i { animation: none; }
  @media (prefers-reduced-motion: reduce) {
    .hd.gone { transform: none; } .dots i { animation: none; }
    .ln.now .w:global(.on) { color: var(--text); } .ln.now .w:global(.on) .lit { display: none; } /* a word lights whole */
  }

  .player { display: flex; flex-direction: column; gap: 10px; }
  .ctl { display: flex; align-items: center; justify-content: center; gap: 28px; padding-bottom: 2px; }
  .play { position: relative; flex: none; width: 76px; height: 76px; border-radius: 50%; display: grid; place-items: center; color: var(--text); }
  @media (max-height: 710px) { .play { width: 62px; height: 62px; } }
  .off :global(svg) { translate: 2px 0; } /* the triangle's weight sits left of its box */
  /* buffering: a thin ring around the button, no layout change */
  .play::after { content: ''; position: absolute; inset: -5px; border-radius: 50%; border: 2px solid transparent; border-top-color: var(--text); opacity: 0; transition: opacity var(--t-base); }
  .play.busy::after { opacity: 1; animation: spin 0.9s linear infinite; }
  .player.calm .play.busy::after { animation: none; }
  .player.asleep .play.busy::after { animation-play-state: paused; }
  @keyframes spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .play.busy::after { animation: none; } }

  .seek { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; padding: 12px 0 4px; touch-action: none; cursor: pointer; outline: none; }
  /* the scrubber: cut where a verse or a chorus starts; held, thicker, with a glow and a larger knob */
  .bar { position: relative; display: block; }
  .track { position: relative; display: block; height: 5px; border-radius: var(--r-full); background: var(--line-2); overflow: hidden; transition: transform var(--t-fast) var(--ease), box-shadow var(--t-base); }
  .held .track { transform: scaleY(1.8); box-shadow: 0 0 0 3px var(--fill); }
  .knob { position: absolute; inset: 0; transform: translateX(calc(var(--p, 0) * 100%)); will-change: transform; pointer-events: none; }
  .knob::after { content: ''; position: absolute; top: 50%; width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%; background: var(--text); transition: transform var(--t-fast) var(--ease); }
  .held .knob::after { transform: scale(1.6); }
  .seek:focus-visible .track { box-shadow: 0 0 0 3px var(--fill-2); }
  .cut { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--bg); }
  .fill { position: absolute; inset: 0; border-radius: inherit; background: var(--text); transform-origin: 0 50%; transform: scaleX(var(--p, 0)); will-change: transform; } /* a transform: set each frame, never laid out */
  .times { position: relative; display: flex; justify-content: space-between; font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-3); }

  /* The old top chip, with the same ring and emblem shrinking into its left end. Its width is steady when a verse
     changes language; only the word fades in. Solid paint under it keeps passing lyrics out of its letters. */
  div.chiprow { position: fixed; top: var(--anthem-top); left: 0; right: 0; display: flex; justify-content: center; pointer-events: none; }
  .chip { display: flex; align-items: center; width: 128px; height: 40px; padding: 0 14px 0 52px; border-radius: var(--r-full);
    background: var(--glass-solid); box-shadow: 0 6px 18px -8px var(--accent); color: var(--text-2); white-space: nowrap; opacity: 0; transform: translateY(-8px) scale(0.86);
    transition: opacity 450ms var(--ease), transform 550ms var(--ease); }
  .chip b { font: var(--type-label); }
  .chip.shown { opacity: 1; transform: none; }
  .calm .chip { transform: none; transition: none; }

  /* repeat and "in the background", round, either side of the play; the second only while it plays */
  .rnd { flex: none; width: 48px; height: 48px; border-radius: 50%; display: grid; place-items: center; color: var(--text-2);
    transition: transform 450ms var(--ease-bounce), background-color var(--t-base), color var(--t-base); }
  .rnd.on { background: var(--text); color: var(--bg); }
  .rnd:disabled { opacity: 0.38; }

  /* the tail: the words fade and can't be tapped (a tap on a line unseen would seek, and lose the award); the award's
     words come up right under the glory. The coin inside it: its grey self under (one still filter, drawn once), its
     colours over it and its light behind it by opacity alone (--c, 0..1, each frame: the compositor's) */
  .tail .ln, .tail .dots { opacity: 0; pointer-events: none; }
  .fin { position: absolute; top: calc(var(--stage) * 1.16); left: 0; right: 0; display: flex; flex-direction: column; align-items: center; gap: var(--s-2);
    padding: 0 var(--gutter); text-align: center;
    opacity: 0; transform: translateY(12px) scale(0.96); transition: opacity 500ms var(--ease), transform 700ms var(--ease); }
  .fin.shown { opacity: 1; transform: none; transition-delay: 260ms; }
  .coin { width: calc(var(--stage) * 0.53); height: 53%; border-radius: 50%; opacity: 0; transition: opacity 900ms var(--ease); }
  .tail .coin { opacity: 1; transition-delay: 300ms; }
  .coin > span { position: absolute; inset: 0; }
  .coin :global(svg) { width: 100%; height: 100%; }
  /* its light, behind it, coming with the colours: a soft gradient of its own (no blur filter), opacity only */
  .halo { position: absolute; inset: -60%; border-radius: 50%; background: radial-gradient(closest-side, white, transparent); opacity: 0; }
  .count .halo { opacity: calc(0.34 * var(--c, 0)); }
  .has .halo { opacity: 0.34; transition: opacity 900ms var(--ease); }
  .grey { filter: grayscale(1) brightness(0.8); opacity: 0.5; }
  .col { opacity: 0; }
  .count .col { opacity: var(--c, 0); }
  .count:not(.calm) .coin { transform: scale(calc(0.94 + 0.06 * var(--c, 0))); }
  .has .col { opacity: 1; }
  .clip { border-radius: 50%; overflow: hidden; } /* the settling light stays on the coin */
  .glint { position: absolute; inset: 0; opacity: 0; background: linear-gradient(90deg, transparent 30%, white 50%, transparent 70%); }
  .cap { font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .big { font: 800 calc(var(--fs-title) * 1.9)/1 var(--font-display); letter-spacing: -0.03em; color: var(--text); }
  .name { font: var(--type-title); letter-spacing: var(--track-title); color: var(--text); }
  .how { max-width: 260px; text-wrap: balance; }
  @media (prefers-reduced-motion: reduce) { .fin { transform: none; } }
</style>
