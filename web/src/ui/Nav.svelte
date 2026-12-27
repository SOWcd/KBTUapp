<script lang="ts">
  // Bottom nav (floating glass: base.css .glass-pill is this bar's recipe, kept there so every island is the same glass): each icon alone;
  // the active one in full ink on a raised lighter pill that glides to it on the glass's
  // spring, a slight stretch on the way. Equal tabs
  // that stay put, so nothing jumps while a drag previews them. The pill is what answers the finger: it is under it
  // in the frame it comes down, lifted into a clear drop, and follows it along the bar; the tab switches on release
  // (let go well off the bar: nothing is chosen). Always the slim size; hides under a sheet (and the Feed). The corner: its own round glass
  // button beside it, KRI (the assistant leads anywhere, the map is its first row); held, the app's places in a menu
  // (Search, Map, Feed, Gallery, News: under the thumb on every screen). The map for a guest and where the assistant
  // is off (BOARD). Telegram on a phone, where Telegram's own controls hold the top corners: the app's menu (the web
  // bar's four dots) is a round glass button of the same size at the bar's other end. It never moves and covers nothing.
  import MapIcon from '@lucide/svelte/icons/map';
  import KriIcon from './KriIcon.svelte';
  import { areaOn, gameInvites, kriCorner } from '../lib/state/session.svelte';
  import { sheets, openMapFrom, irisFrom } from '../lib/state/sheets';
  import { ui, goTab, type Tab } from '../lib/state/ui.svelte';
  import { haptic, inTelegram } from '../lib/tg';
  import { idle } from '../lib/state/tabs.svelte';
  import Badge from './Badge.svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { glass, refract } from './glass';
  import { motion } from './motion';
  import { calm } from './fold';
  import { TAB_ICON } from './icons';

  // the tabs shown (the forum only where the server opened it), each with its label and dot
  let { tabs, labels, dot = [] }: { tabs: Tab[]; labels: string[]; dot?: boolean[] } = $props();
  const N = $derived(tabs.length);

  let preview = $state<number | null>(null);
  const shown = $derived(preview == null ? tabs.indexOf(ui.tab) : Math.min(preview, N - 1)); // (a tab may go while a finger holds the bar)
  // under a finger that moves along the bar the pill is where the finger is, between two tabs too
  let follow = $state<number | null>(null);

  let bar: HTMLElement;
  let lens: HTMLSpanElement;
  // one motion: the pill glides on the glass's spring (`translate`, .lens below) and stretches a little on the same clock
  // (the tokens, read once), so the stretch peaks half-way there and is gone as it lands; it grows with the distance.
  // The icon it lands on gives and springs back: chosen, it is alive. `transform` alone, the origin never moves:
  // compositor only. None on the first paint, under reduced motion or power saving
  let was = -1, run: Animation | undefined, peak = [1, 1];
  $effect(() => {
    const i = shown, d = Math.min(Math.abs(i - was), 3);
    if (was >= 0 && d && lens.animate && !calm()) {
      const s = 0.03 + 0.03 * d, along = 1 + s, across = 1 - s * 0.4;
      // the side rail (a computer) runs down: the stretch is along it
      const to = rail() ? [across, along] : [along, across];
      // fast taps: the next stretch starts from where the last one stands (its clock, no style is read), never from flat
      const k = run?.playState === 'running' ? Math.sin(Math.PI * Number(run.effect?.getComputedTiming().progress ?? 1)) : 0;
      run?.cancel();
      run = lens.animate({ transform: [`scale(${1 + (peak[0] - 1) * k}, ${1 + (peak[1] - 1) * k})`, `scale(${to[0]}, ${to[1]})`, 'scale(1)'], easing: ['ease-out', 'ease-in-out'] }, { duration: motion().slow, easing: motion().easeSpring });
      peak = to;
      bar.querySelectorAll('.ic')[i]?.animate({ transform: ['scale(1)', 'scale(0.84)', 'scale(1)'], offset: [0, 0.2, 1], easing: ['ease-out', motion().easeBounce] }, { duration: motion().spring });
    }
    was = i;
  });
  // lifted: the pill grows into a clear drop while a finger holds it, as iOS 26's selection does; it settles back flat
  // on release
  let lift = $state(false);
  // one finger owns the bar (`id`); the bar's box and direction are read once, as it comes down (`r`, `v`): no layout per move
  let drag: null | { id: number; x: number; on: boolean; v: boolean; r: DOMRect } = null, done = -1e9;
  // along the bar: across a phone's, down a computer's side rail (no layout is read to tell)
  const rail = () => matchMedia('(min-width: 800px)').matches && !('ntabs' in document.documentElement.dataset);
  // where along the bar, in tabs: 0 is the first one's leading edge, the bar's 4 px of padding in
  const pos = (x: number, y: number, { v, r }: { v: boolean; r: DOMRect }) => (v ? (y - r.top - 4) / (r.height - 8) : (x - r.left - 4) / (r.width - 8)) * N;
  const clamp = (v: number) => Math.max(0, Math.min(N - 1, v));
  function down(e: PointerEvent) {
    if (e.button || !e.isPrimary) return; // a second finger is not a second choice
    const v = rail();
    drag = { id: e.pointerId, x: v ? e.clientY : e.clientX, on: false, v, r: bar.getBoundingClientRect() };
    try { bar.setPointerCapture(e.pointerId); } catch { /* a made-up pointer */ } // let go anywhere, the bar hears it
    preview = clamp(Math.floor(pos(e.clientX, e.clientY, drag))); lift = true;
    // a tap lasts some 80 ms: the page under the finger is laid out and painted in that time, unseen, so letting go
    // only shows it (drawn inside the release, the Afisha held the frame for 100 ms and more on a slow phone). After
    // the pill's own first frame; let go of a moment later, whatever the finger went on to do
    const k = tabs[preview];
    requestAnimationFrame(() => setTimeout(() => { ui.aim = k; setTimeout(() => { if (ui.aim === k) ui.aim = null; }, 1000); }));
  }
  // the pill keeps to the finger a press's time behind, the weight: a frame at a time, by script. As a transition started
  // again on every move it ended between the moves of a slow finger, and the pill stood and jumped
  let aim = 0, chasing = 0, last = 0;
  function chase(now: number) {
    chasing = 0;
    if (follow == null) return;
    follow += (aim - follow) * Math.min(1, Math.max(0, now - last) / motion().press);
    last = now;
    if (Math.abs(aim - follow) < 0.004) follow = aim; else chasing = requestAnimationFrame(chase);
  }
  function moveP(e: PointerEvent) {
    const d = drag;
    if (!d || e.pointerId !== d.id) return;
    if (!d.on) {
      if (Math.abs((d.v ? e.clientY : e.clientX) - d.x) < 8) return;
      d.on = true;
      // one thing moves under the finger, the pill: the press's light (glass.ts bloomAt) goes out, or a slow finger showed a second one trailing it
      bar.querySelectorAll('.glass-fx').forEach((l) => l.animate({ opacity: 0 }, { duration: motion().base, fill: 'forwards' }));
      const l = lens.getBoundingClientRect();
      follow = pos(l.left + l.width / 2, l.top + l.height / 2, d) - 0.5; // from where it stands, on its way to the finger's tab too
    }
    const p = pos(e.clientX, e.clientY, d), i = clamp(Math.floor(p));
    aim = clamp(p - 0.5);
    if (calm()) follow = aim;
    else if (!chasing) { last = performance.now(); chasing = requestAnimationFrame(chase); }
    if (i !== preview) { preview = i; haptic.select(); }
  }
  // let go, or the hold is over with no release heard (the capture lost, the window left or turned): nothing stays lifted
  function up(e: Event) {
    const d = drag;
    if (!d || ('pointerId' in e && e.pointerId !== d.id)) return;
    drag = null; lift = false; preview = follow = null; // (nothing is drawn in between: a chosen tab takes `preview` again below)
    if (e.type !== 'pointerup') return;
    // the tab under the finger as it lets go, on the bar as it is now (the last move may be unheard, a tab may have come or gone)
    const { clientX: x, clientY: y, timeStamp } = e as PointerEvent, r = bar.getBoundingClientRect(), off = 48;
    if (x < r.left - off || x > r.right + off || y < r.top - off || y > r.bottom + off) return;
    done = timeStamp; // the click that follows this release is not a second choice
    const i = clamp(Math.floor(pos(x, y, { v: d.v, r }))), tab = tabs[i];
    if (!d.on) return goTab(tab); // a tap: the pill has been on its way since the finger came down
    // a drag: the pill sets off first, the page a frame later. In one task the page's layout came before the glide's
    // first frame, and the pill stood still for 50 to 100 ms on every release
    preview = i;
    requestAnimationFrame(() => setTimeout(() => { if (!drag) preview = null; goTab(tab); }));
  }
  // the button, swollen under the finger (--swell), gives as it is let go and springs back as the map (CampusMap's iris) or KRI grows out of it
  const give = (b: HTMLElement) => b.animate([{ transform: 'scale(1.06)' }, { transform: 'scale(0.9)', offset: 0.35 }, { transform: 'scale(1.06)', offset: 0.75 }, { transform: 'scale(1)' }], { duration: motion().slow, easing: 'ease-out' });
  function openMap(e: MouseEvent) { if (!calm()) give(e.currentTarget as HTMLElement); openMapFrom(e); }
  // the chunk on the press, not the click: by the release it has been loading for the whole press
  const kri = $derived(kriCorner());
  const warm = () => { void (kri ? import('../screens/assistant/Assistant.svelte') : import('../screens/map/CampusMap.svelte')).catch(() => {}); };
  let lib: typeof import('./places') | undefined;
  const placesChunk = () => import('./places').then((m) => (lib = m));
  // the menu's chunk in an idle moment: its first tap fetches nothing and opens in the tap's own frame
  const dots = $derived(inTelegram && !ui.pills);
  if (inTelegram) idle(() => void placesChunk().catch(() => {}));
  function menu(e: MouseEvent) {
    const b = e.currentTarget as HTMLElement;
    haptic.select();
    if (!calm()) give(b);
    if (lib) lib.openApp(b);
    else void placesChunk().then((m) => m.openApp(b)).catch(() => {});
  }
  // the long press: a still finger for 450 ms (or a right click); the tap that ends it is not also KRI
  let hold: ReturnType<typeof setTimeout> | undefined, held = false, from = { x: 0, y: 0 };
  function grab(e: PointerEvent) {
    warm();
    if (kri) void placesChunk().catch(() => {});
    held = false;
    clearTimeout(hold);
    if (!kri || e.button !== 0) return;
    from = { x: e.clientX, y: e.clientY };
    const b = e.currentTarget as HTMLElement;
    hold = setTimeout(() => places(b), 450);
  }
  const still = (e: PointerEvent) => { if (Math.hypot(e.clientX - from.x, e.clientY - from.y) > 10) clearTimeout(hold); };
  const letGo = () => clearTimeout(hold); // a mouse that slid off it too: its release is heard nowhere, and the menu opened on its own
  function places(b: HTMLElement) {
    held = true;
    haptic.rigid();
    void placesChunk().then((m) => m.openPlaces(b)).catch(() => {});
  }
  function context(e: MouseEvent) {
    if (!kri) return;
    e.preventDefault();
    clearTimeout(hold);
    if (!held) places(e.currentTarget as HTMLElement);
  }
  function corner(e: MouseEvent) {
    if (held) { held = false; return; }
    if (!kri) return openMap(e);
    if (!calm()) {
      irisFrom(e, true);
      give(e.currentTarget as HTMLElement);
    }
    sheets.assistant();
  }
  // the keyboard, a screen reader, a script: a click with no finger (detail 0); a finger's own was chosen as it let go
  function pick(e: MouseEvent, i: number) { if (e.detail && e.timeStamp - done < 700) return; goTab(tabs[i]); }
</script>

<svelte:window onblur={up} onresize={up} />
<div class="dock" class:three={dots}>
{#if dots}
<button class="menub glass glass-pill" type="button" aria-label={t('web.menu')} aria-haspopup="menu" use:glass={{ bloom: true }} use:refract onclick={menu}>
  <span class="tone-base" aria-hidden="true"></span>
  <span class="dots" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
  {#if gameInvites()}<span class="cnt" aria-hidden="true"><Badge n={gameInvites()} /></span>{/if}
</button>
{/if}
<nav class="nav glass glass-pill" class:lift class:follow={follow != null} bind:this={bar} aria-label={t('nav.label')} use:glass={{ bloom: true }} use:refract
     onpointerdown={down} onpointermove={moveP} onpointerup={up} onpointercancel={up} onlostpointercapture={up} style:--n={N}>
  <span class="tone-base" aria-hidden="true"></span>
  <span class="lens" bind:this={lens} style:--i={follow ?? shown} aria-hidden="true"></span>
  {#each tabs as tab, i (tab)}
    {@const Icon = TAB_ICON[tab]}
    <button class="tab" class:on={shown === i} aria-current={ui.tab === tab ? 'page' : undefined} aria-label={dot[i] ? `${labels[i]}, ${t('nav.unread')}` : labels[i]} onclick={(e) => pick(e, i)}>
      <span class="ic">
        <Icon size={24} strokeWidth={2} />
        {#if dot[i]}<i class="dot"></i>{/if}
      </span>
      <span class="lb" aria-hidden="true">{labels[i]}</span>
    </button>
  {/each}
</nav>
<!-- KRI beside the tabs, under the thumb on every screen; a round glass button of its own, like iOS 26's search, so
     the tabs keep their width. Its class stays .mapb: the map's iris closes into it when it opened from here -->
{#if kri || areaOn('map')}
<button class="mapb glass glass-pill" aria-label={kri ? t('as.askAi') : t('map.open')} use:glass={{ bloom: true }} use:refract
        onpointerdown={grab} onpointermove={still} onpointerup={letGo} onpointercancel={letGo} onpointerleave={letGo} oncontextmenu={context} onclick={corner}>
  <span class="tone-base" aria-hidden="true"></span>
  {#if kri}<KriIcon size={24} />{:else}<MapIcon size={24} strokeWidth={2} />{/if}
</button>
{/if}
</div>

<style>
  .dock {
    position: absolute; left: 16px; right: 16px; bottom: var(--nav-bottom); z-index: var(--z-nav);
    display: flex; justify-content: center; align-items: center; gap: 8px; pointer-events: none;
    transition: transform var(--glide-back), visibility 0s; /* back on the glass's spring: there before the sheet that covered it has gone, then it settles */
  }
  .dock > * { pointer-events: auto; }
  /* the iPhone app draws the tabs natively (lib/native.ts 'tabs'): the corner button alone, at the right above that bar */
  :global(html[data-ntabs]) .nav { display: none; }
  :global(html[data-ntabs]) .dock { justify-content: flex-end; bottom: calc(var(--safe-bottom) + var(--nav-h) + 10px); }
  /* gone once it has slid away: off screen its two backdrop filters were still composited under every sheet and the
     map (iOS has a budget for them, the map's glass drew without its backdrop once it ran short); back at once */
  :global(html[data-navoff]) .dock { transform: translateY(calc(100% + 40px)); visibility: hidden;
    transition: transform var(--t-slow) var(--ease-spring), visibility 0s var(--t-slow); }
  .nav, .mapb, .menub {
    position: relative; flex: none; height: var(--nav-size); border-radius: var(--r-full); touch-action: none; overflow: hidden;
    background: none; /* the body is .tone-base (it glides to solid and back: base.css glass-wake) */
  }
  .nav { width: min(250px, calc(100% - 70px)); padding: 4px; display: flex; } /* 70: the corner button, the gap and a hair; at 320 px each tab still holds its name */
  .mapb, .menub { width: var(--nav-size); display: grid; place-items: center; color: var(--text); -webkit-touch-callout: none; -webkit-user-select: none; user-select: none; }
  .mapb > :global(svg) { position: relative; }
  /* a glass island under the finger: it swells in a press's time and springs back let go (the tokens every island reads) */
  .mapb, .menub { transition: transform var(--t-spring) var(--ease-bounce); }
  .mapb:active, .menub:active { transform: scale(var(--swell)); opacity: 1; transition-duration: var(--t-press); }
  /* a round button at each end: the tabs give them their room, and on the narrowest phones the bar its side margins */
  @media (max-width: 799px) { .three .nav { width: min(250px, calc(100% - 124px)); } }
  @media (max-width: 340px) { .dock.three { left: 10px; right: 10px; gap: 6px; } .three .nav { width: calc(100% - 120px); } }
  /* the web bar's four dots: the same menu, the same mark */
  .dots { position: relative; display: grid; grid-template-columns: 6px 6px; gap: 5px; }
  .dots i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
  /* pressed, the four draw together; let go, they spring apart as the menu grows out of them */
  .dots { transition: transform var(--t-spring) var(--ease-bounce); }
  .menub:active .dots { transform: scale(0.8); transition-duration: var(--t-press); }
  .cnt { position: absolute; top: 7px; right: 7px; display: flex; pointer-events: none; } /* the chess challenges waiting (its Games tile) */
  /* the lens: a raised glass pill behind the active tab (lighter than the bar in both themes, a soft shadow under it).
     Three properties, one each, so they compose on the compositor: `translate` slides it on the glass's spring (the pages
     crossfade on the same clock, App's .tab), `scale` is the lift, `transform` the stretch on the way (the script) */
  .lens {
    position: absolute; top: 4px; bottom: 4px; left: 4px; width: calc((100% - 8px) / var(--n)); border-radius: var(--r-full);
    /* a convex body: lighter at the top, like the bar itself */
    background: linear-gradient(var(--lens-top), transparent 70%), var(--lens);
    box-shadow: var(--lens-shadow);
    translate: calc(var(--i) * 100%) 0;
    transition: translate var(--t-slow) var(--ease-glass), scale var(--t-spring) var(--ease-bounce), background-color var(--t-base) var(--ease), box-shadow var(--t-base) var(--ease);
  }
  /* under a moving finger the script moves it (chase) */
  .nav.follow .lens { transition: scale var(--t-base) var(--ease-bounce), background-color var(--t-base) var(--ease), box-shadow var(--t-base) var(--ease); }
  @media (prefers-reduced-motion: reduce) {
    .lens, .nav.follow .lens, .nav.lift:not(.follow) .lens { transition: none; animation: none; }
  }
  /* its own rim, lit from the same side as the bar's (the bar's --hx/--ox follow the tilt) */
  .lens::after {
    content: ''; position: absolute; inset: 0; padding: 1px; border-radius: inherit; pointer-events: none;
    background:
      radial-gradient(ellipse 60% 150% at var(--hx) 0%, var(--lens-rim), transparent 72%),
      radial-gradient(ellipse 50% 140% at var(--ox) 100%, var(--lens-rim-low), transparent 72%);
    -webkit-mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    -webkit-mask-composite: xor;
    mask-composite: exclude;
  }
  /* held: a clear drop that rises off the bar; the icon under it magnified */
  /* (a layer of its own for the whole hold, not one made and dropped between the moves) */
  .nav.lift .lens { will-change: transform; scale: 1.07 1.1; background-color: var(--lens-lift); box-shadow: var(--lens-lift-shadow); }
  .nav.lift:not(.follow) .lens { transition-duration: var(--t-slow), var(--t-base), var(--t-base), var(--t-base); }
  .nav.lift .tab.on .ic { scale: 1.12; }
  .tab {
    position: relative; flex: 1 1 0; min-width: 0; padding: 0 2px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
    color: var(--dock-ink); border-radius: var(--r-full);
    transition: color var(--t-base) var(--ease);
  }
  .tab:active { transform: none; opacity: 1; } /* the pill under the finger is the press: the tab itself stays put */
  .tab.on { color: var(--text); }
  .ic { position: relative; display: inline-flex; flex: none; transition: transform var(--t-slow) var(--ease-spring), scale var(--t-spring) var(--ease-bounce); }
  .dot { position: absolute; top: -1px; right: -3px; width: 8px; height: 8px; border-radius: 50%; background: var(--danger); }
  .lb { display: none; }
  /* a computer (or a tablet): the tabs are a side rail, a tall glass island on the left of the window, each icon with its
     name under it (a mouse has no long press to learn them); KRI's round button under it. Under a sheet it slides away left */
  @media (min-width: 800px) {
    :global(html:not([data-ntabs])) .dock { left: 20px; right: auto; top: 50%; bottom: auto; translate: 0 -50%; flex-direction: column; gap: 10px; }
    :global(html[data-navoff]:not([data-ntabs])) .dock { transform: translateX(calc(-100% - 40px)); }
    :global(html:not([data-ntabs])) .nav { flex-direction: column; width: 76px; height: auto; border-radius: var(--r-full); }
    :global(html:not([data-ntabs])) .tab { flex: none; height: 62px; gap: 4px; }
    :global(html:not([data-ntabs])) .lb { display: block; max-width: 100%; font: var(--type-micro); letter-spacing: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    :global(html:not([data-ntabs])) .lens { left: 4px; right: 4px; bottom: auto; width: auto; height: calc((100% - 8px) / var(--n)); translate: 0 calc(var(--i) * 100%); }
    :global(html:not([data-ntabs])) :is(.mapb, .menub) { width: 60px; height: 60px; }
  }
  /* a mouse: the tab under it lights up a step, as the menu's rows do */
  @media (hover: hover) and (pointer: fine) {
    .tab:not(.on):hover { color: var(--text); }
    .mapb:hover, .menub:hover { filter: brightness(1.12); }
  }
</style>
