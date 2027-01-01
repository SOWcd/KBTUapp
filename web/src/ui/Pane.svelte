<script lang="ts" module>
  /** a page's own way out of the tapped thing and back into it: `open` runs now, `shut` is the way back (null: the plain one) */
  export type Door = (from: Element, pane: HTMLElement) => { open: Animation; shut: () => Animation | null } | null;
</script>

<script lang="ts">
  // A page pushed over another, the phone's own way (Settings' rows, like Apple's; a sheet from below reads
  // as cheap there): it slides in from the right while the page under it (a tab, a sheet, another pane) drifts left;
  // Telegram's Back or a swipe from the left edge takes it away the same road (no "‹ Back" of our own:
  // Telegram's is the only Back button). The capsule names the screen, once: a large title of
  // its own stands in the page only when it says more than the capsule does (a person's or a club's name; it fits its
  // line, 34 down to 24).
  // Text typed and not sent asks before a hand closes it, as in a Sheet.
  import { statusLayer } from '../lib/statusColor';
  import { takeIris, takeRise, irisOpen, irisShut, focusBack } from '../lib/state/sheets';
  import type { Component, Snippet } from 'svelte';
  import { onMount, untrack } from 'svelte';
  import { removeOverlay, close, hideChrome, type Overlay } from '../lib/state/ui.svelte';
  import { fitTitle, largeTitle } from './title';
  import { unsent } from './guard';
  import { phoneSwipes } from '../lib/tg';
  import { wrapTab } from './tabWrap';
  import { calm } from './fold';
  import { motion as tokens } from './motion';
  import { tapped, way, curve, type Start } from './rise';

  //   capsuleTitle: the short screen name when the body title is a person, club or other long heading
  //   bare: no large title of ours, the page brings its own (Studio's club header) and says when it scrolls away
  //   keeps: its fields write straight into the form under it (a form's sub-page): Back leaves with them, nothing to ask
  //   grows: it comes out of the card that was tapped (lib/state/sheets riseFrom: my club's badge) and goes back into it:
  //          the sheet's rise (ui/rise.ts), with the card itself on top of the page, giving way as it opens
  //   door: its own way out of the tapped thing and back into it (GPA Quest's card): given the thing, it opens the pane
  //         and returns the way back (null when the thing is gone: the plain push off to the right)
  //   glow: a soft tint of the brand's colours over the ground, still while the page scrolls (no flat black slab)
  let { overlay, title, capsuleTitle = title, icon, bare = false, keeps = false, grows = false, door, glow = false, children }: { overlay: Overlay; title: string; capsuleTitle?: string; icon: Component<any>; bare?: boolean; keeps?: boolean; grows?: boolean; door?: Door; glow?: boolean; children: Snippet } = $props();
  $effect(() => { overlay.title = capsuleTitle; overlay.icon = icon; });
  const headed = $derived(!bare && title !== capsuleTitle);

  let el: HTMLDivElement;
  let gone = false, dx = 0, x0: number | null = null, lift: Animation | undefined;
  let chrome: (bar?: boolean) => void = () => {}; // gives the app's bars back (hideChrome)
  const iris = takeIris(); // out of a round button (irisFrom) and back into it (the door), else the push from the right
  if (iris && !iris.fly) overlay.front = false; // behind the top bars from its first frame, until its door crosses them (irisOpen); the assistant's own opening crosses nothing
  let scrolled = $state(false);
  const EASE = 'cubic-bezier(.32,.72,0,1)';
  const ms = (n: number) => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : n);
  const guard = unsent(() => overlay, () => el);

  // the page under it drifts left and dims (base.css .pane-under), whatever it is; back in place however this one leaves
  let under: Element | null = null;
  function drift() {
    for (let n = el.previousElementSibling; n; n = n.previousElementSibling) {
      if (n.matches('.sheet, .pane, section.tab.on, [data-page]')) { under = n; break; }
    }
    // (the door comes out of its button, and what grows out of its card, over a page that stays put: that is the way back)
    if (!iris && !grown && !doorway) under?.classList.add('pane-host', 'pane-under');
  }
  function undrift() {
    const u = under;
    under = null;
    if (!u) return;
    u.classList.remove('pane-under', 'pane-buried');
    setTimeout(() => { if (!u.classList.contains('pane-under')) u.classList.remove('pane-host'); }, 460);
  }

  // the growth: the pane's box runs from the card's to the screen's and back, its content whole inside it, and over them
  // the card (a still copy, gone at rest). `at`: how open it is at a moment (0 the card, 1 the page)
  const card = untrack(() => (grows || door ? takeRise()?.el : null));
  let doorway: ReturnType<Door> | null = null;
  const ease = curve(tokens().easeSpring);
  let seed: Start | null = null, grown: Animation[] | null = null;
  let copy: HTMLElement | null = null;
  function grow(g: Start, at: (u: number) => number, stay = false): Animation {
    const kids = [...el.children] as HTMLElement[], src = card as HTMLElement, w = src.offsetWidth, h = src.offsetHeight, top = el.scrollTop;
    const frames = way(g, kids.map((c) => ({ x: c.offsetLeft, y: c.offsetTop - top })), (u) => ({ open: at(u), solid: 1 }));
    const last = frames[0].length - 1, mix = (a: number, b: number, o: number) => a + (b - a) * o;
    // the copy keeps the card's shape at the pane's width, whatever the pane's own stretch
    const over = frames[0].map((_, i) => { const o = at(i / last), k = mix(g.w, g.pw, o); return { transform: `scale(${g.pw / w}, ${(k / w) / (mix(g.h, g.ph, o) / g.ph)})`, opacity: Math.max(0, 1 - o * 1.7) }; });
    copy = src.cloneNode(true) as HTMLElement;
    copy.inert = true; copy.setAttribute('aria-hidden', 'true');
    Object.assign(copy.style, { position: 'absolute', zIndex: '20', top: `${top}px`, left: '0', width: `${w}px`, height: `${h}px`, margin: '0' });
    el.append(copy);
    const all = [el, ...kids, copy];
    el.classList.add('growing');
    grown = all.map((n, i) => { n.style.transformOrigin = '0 0'; return n.animate(frames[i] ?? over, { duration: tokens().spring, fill: stay ? 'forwards' : 'none' }); });
    return grown[0];
  }
  function rest() {
    for (const a of grown ?? []) a.cancel();
    copy?.remove(); copy = null;
    el.classList.remove('growing');
    for (const n of [el, ...el.children] as HTMLElement[]) n.style.transformOrigin = '';
  }

  onMount(() => {
    overlay.quiet = bare || headed; // its own title is in view at first
    chrome = hideChrome(false, true);
    if (card && !iris && !calm()) { if (door) doorway = door(card, el); else seed = tapped(el, card); }
    const opening = doorway?.open ?? (seed && grow(seed, ease));
    drift();
    // in place, it hides the page under it (ui/Sheet's buried: what is never seen paints nothing, Android's GPU tiles ran out)
    lift = opening ?? (iris ? irisOpen(el, iris, overlay) : el.animate([{ transform: 'translate3d(100%,0,0)' }, { transform: 'translate3d(0,0,0)' }], { duration: ms(440), easing: EASE }));
    lift.finished.then(() => { if (gone) return; if (opening) rest(); under?.classList.add('pane-buried'); }, () => {});
    el.addEventListener('focusin', guard.focusin);
    // keyboard and screen readers, as in a Sheet: focus into the page as it opens, Tab kept in it, back to the opener after
    const from = document.activeElement as HTMLElement | null, wrap = (e: KeyboardEvent) => wrapTab(e, el);
    el.addEventListener('keydown', wrap);
    requestAnimationFrame(() => { if (el?.isConnected && !el.contains(document.activeElement)) el.focus({ preventScroll: true }); });
    return () => { lift?.cancel(); chrome(); undrift(); focusBack(from, iris); };
  });
  function leave() {
    if (gone) return;
    gone = true;
    chrome(true); // one movement: the bar comes back in this frame (the door's button is in its place to fold into)
    // back into the card it came out of, from wherever it stands; the card gone or off the screen, or a swipe: off to the right
    if (doorway && !dx) { undrift(); const shut = doorway.shut(); if (shut) { shut.onfinish = () => removeOverlay(overlay.id); return; } }
    if (seed && !dx && !calm()) {
      const g = grown![0], was = g.playState === 'running' ? ease(Number(g.currentTime) / tokens().spring) : 1;
      rest();
      const into = tapped(el, card!) ?? (was < 1 ? seed : null);
      if (into) { undrift(); grow(into, (u) => was * (1 - ease(u)), true).onfinish = () => removeOverlay(overlay.id); return; }
    }
    undrift();
    if (dx) { lift?.cancel(); rest(); } // a swipe while it opens: the door's ripple, or the growth, stops with it
    // (a swipe goes on the way the finger took it)
    const a = iris && !dx ? irisShut(el, iris, overlay) : el.animate([{ transform: `translate3d(${dx}px,0,0)` }, { transform: 'translate3d(100%,0,0)' }], { duration: ms(320), easing: 'cubic-bezier(.4,0,.2,1)', fill: 'forwards' });
    a.onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => {
    if (!overlay.closing) return;
    if (!keeps && guard.typed()) { overlay.closing = false; el.style.transform = ''; dx = 0; guard.ask(); return; }
    leave();
  });

  // a swipe from the left edge follows the finger; past a third of the width (or a flick) it goes, else it springs back
  // (phoneSwipes: the phone's own swipe does it, and ours under it was a second page moving)
  let t0 = 0;
  function down(e: PointerEvent) { if (!phoneSwipes && e.clientX < 24 && !(e.target as Element).closest('button, input, a')) { x0 = e.clientX; t0 = e.timeStamp; el.setPointerCapture(e.pointerId); under?.classList.remove('pane-buried'); } }
  function move(e: PointerEvent) { if (x0 == null) return; dx = Math.max(0, e.clientX - x0); el.style.transform = `translate3d(${dx}px,0,0)`; }
  function up(e: PointerEvent) {
    if (x0 == null) return;
    x0 = null;
    if (dx > el.clientWidth / 3 || dx / Math.max(1, e.timeStamp - t0) > 0.6) { close(overlay.id, true); if (overlay.closing) return; }
    el.animate([{ transform: `translate3d(${dx}px,0,0)` }, { transform: 'translate3d(0,0,0)' }], { duration: ms(260), easing: EASE })
      .finished.then(() => { if (!gone && x0 == null) under?.classList.add('pane-buried'); }, () => {});
    el.style.transform = ''; dx = 0;
  }
</script>

<div use:statusLayer={'page'} class="pane scroll" class:glow class:scrolled role="region" aria-label={title} tabindex="-1" bind:this={el} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up}
  onscroll={() => { if (scrolled !== el.scrollTop > 2) scrolled = !scrolled; }}>
  <div class="edge" aria-hidden="true"></div>
  {#if headed}<h1 class="ttl" use:fitTitle use:largeTitle={(g) => (overlay.quiet = !g)}>{title}</h1>{:else if !bare}<div class="lead"></div>{/if}
  {@render children()}
  <div class="tail"></div>
</div>

<style>
  .pane { position: fixed; inset: 0; bottom: auto; height: var(--app-h, 100%); z-index: var(--z-sheet); padding: var(--page-top) var(--gutter) 0; background: var(--bg);
    box-shadow: -18px 0 40px -16px rgba(0, 0, 0, 0.45); touch-action: pan-y; }
  :global(:root[data-web='']) .pane { bottom: 0; height: auto; }
  .pane:focus { outline: none; }
  .pane:global(.growing) { overflow: hidden; box-shadow: none; }
  /* the scroll edge: content fades out under the capsule instead of running into it. A strip of the page's own colour
     held at the top (no net height), not a mask on the pane: a masked pane was clear up there, and the page under it
     (drifted left, dimmed) read through beside the capsule. Sticky offsets count from inside the pane's padding. */
  .edge { position: sticky; top: calc(-1 * var(--page-top)); z-index: calc(var(--z-sticky) + 1); height: var(--page-top);
    margin: calc(-1 * var(--page-top)) calc(-1 * var(--gutter)) 0; background: var(--bg); pointer-events: none; opacity: 0;
    -webkit-mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); mask-image: linear-gradient(black var(--edge-from), transparent var(--edge-to)); }
  .scrolled .edge { opacity: 1; }
  /* sizes in viewport units, not %: the pane and its scroll edge share a top and a width, so the edge's strip shows the
     same glow it covers. A background on the scroller itself stays put while the content scrolls.
     The glow runs up under the clock wherever the page draws there (Telegram fullscreen, the home-screen app in dark).
     Where a flat strip sits above the page instead (iOS's own status bar in light, an app installed before the
     translucent style, Telegram's header: safe-top is 0), the cut glow was a hard edge under it (owner, Nov 25): the
     first 64 px ease from the plain ground into the glow, so the strip and the page join; with any safe-top --seam is 0.
     --g is --bg as a triple: rgba() stops, since a colour mix drops the whole declaration on iOS before 16.2 */
  .glow, .glow .edge { --tint-b: rgba(120, 120, 128, 0.1); --g: 0, 0, 0; --seam: max(0px, calc(64px - var(--safe-top) * 100));
    background: linear-gradient(rgba(var(--g), 1), rgba(var(--g), 0.7) calc(var(--seam) * 0.2), rgba(var(--g), 0.38) calc(var(--seam) * 0.45),
                  rgba(var(--g), 0.12) calc(var(--seam) * 0.72), rgba(var(--g), 0) var(--seam)),
                radial-gradient(140vw 60vh at 15% -12vh, var(--fill), transparent 70%),
                radial-gradient(110vw 55vh at 105% 110vh, var(--tint-b), transparent 70%), var(--bg); }
  :global(.theme-light) .glow, :global(.theme-light) .glow .edge { --tint-b: rgba(120, 120, 128, 0.06); --g: 242, 242, 247; }
  .ttl { margin: 8px 4px 18px; font: 700 var(--fs-title)/1.05 var(--font-display); letter-spacing: -0.04em; overflow-wrap: break-word; }
  .lead { height: var(--s-2); }
  .tail { height: calc(var(--safe-bottom) + 40px); }
</style>
