<script lang="ts">
  // Bottom sheet: a solid surface (--sheet) over a scrim, the same on every platform; the glass is in the islands on it,
  // never the sheet itself (a blurred, dimmed page read as grey mud and cost a full-screen backdrop on every open).
  // A partial one floats clear of the screen's edges; one that takes the screen stands on its bottom edge.
  // Its footer is no bar: the actions float over the body, which scrolls under them. Closes by Telegram's Back button, a tap on the
  // scrim, or a pull down — from the grip, or from the content when it is scrolled to the top.
  // The drag writes transform directly (no reactive state per frame); exit runs, then the overlay
  // is removed from the stack.
  import type { Component, Snippet } from 'svelte';
  import { takeIris, takeRise, irisOpen, irisShut, focusBack, kri } from '../lib/state/sheets';
  import { onMount, untrack } from 'svelte';
  import { keyboard, editing, KB_MS, kbEase, riseMs, roomAbove } from '../lib/state/keyboard.svelte';
  import { removeOverlay, close, hideChrome, barThrough, overlays, type Overlay } from '../lib/state/ui.svelte';
  import { haptic } from '../lib/tg';
  import { statusLayer } from '../lib/statusColor';
  import { calm } from './fold';
  import { motion as tokens } from './motion';
  import { tapped, way, curve, type Start } from './rise';
  import { unsent } from './guard';
  import { wrapTab } from './tabWrap';

  // heading: the sheet's title in its own header row, at the top, wrapping, never cut (the design system: 50 of 56 Russian
  // titles didn't fit the capsule at 320 px). actions: that row's buttons on the right (a ⋯, for example).
  // title: what the capsule says while this sheet is on top, beside the icon: the short name of the place ("Games",
  // "Profile"), as a tab's capsule names its tab. Detailed headings stay in the sheet body.
  // hold: while it says true, a close (Back, scrim, pull) is turned back — the sheet springs home and onhold runs (ask first).
  // Without one, text typed here and not sent asks before a hand closes it (a pull lost a club's application).
  // shut: the assistant's screen, which fades whole under reduced motion and power saving (ui/drop.ts)
  // bleed: its content starts with a picture that takes the sheet's top edge to edge; the grip lies on it
  // glassfoot: the footer is a glass bar; the body shows through it instead of dissolving above it.
  // Sizes by one rule: WORK (many steps, minutes: admin, registry, event management, forms) is `full`,
  // the whole screen under the capsule, closed by Back only (a pull must not drop work); LOOKING at one thing is `tall`,
  // up to the capsule; ONE DECISION is neither: as tall as its content. A sheet whose content arrives after it opens is
  // `tall` too: its height then never changes under the eye.
  type Props = { overlay: Overlay; title: string; heading?: string; actions?: Snippet; icon: Component<any>; tall?: boolean; full?: boolean; shut?: boolean; glassfoot?: boolean; bleed?: boolean;
    children: Snippet; footer?: Snippet; opener?: HTMLElement | null; hold?: () => boolean; onhold?: () => void; replaces?: number };
  let { overlay, title, heading, actions, icon, tall = false, full = false, shut = false, glassfoot = false, bleed = false, children, footer, opener, hold, onhold, replaces }: Props = $props();
  const iris = takeIris(); // opened out of a round button (lib/state/sheets irisFrom) instead of the rise
  if (iris && !iris.fly) overlay.front = false; // behind the top bars from its first frame, until its door crosses them (irisOpen); the assistant's own opening crosses nothing
  // what was tapped (lib/state/sheets riseFrom): the sheet grows out of it and goes back into it (ui/rise.ts) wherever
  // it is still on the screen; a pull, reduced motion, power saving and a computer's dialog keep the plain way
  const tap = takeRise(), src = tap?.el;
  let seed: Start | null = null, rose = false, rising = $state(false), parts: Animation[] = [];
  // the panel and each of its children on one clock (ui/rise way), each about a corner that stays put (the footer's
  // content may arrive after the tap: its bottom is the panel's); stay: it ends as the thing and is gone
  function fly(g: Start, at: Parameters<typeof way>[2], stay = false) {
    const els = [panel, ...panel.children] as HTMLElement[];
    const frames = way(g, els.slice(1).map((c) => (c === foot ? { x: 0, y: g.ph } : { x: c.offsetLeft, y: c.offsetTop })), at);
    const all = els.map((el, i) => { el.style.transformOrigin = el === foot ? '0 100%' : '0 0'; return el.animate(frames[i], { duration: tokens().slow, fill: stay ? 'forwards' : 'none' }); });
    parts = all.slice(1);
    return all[0];
  }
  const landed = () => { for (const el of [panel, ...panel.children] as HTMLElement[]) el.style.transformOrigin = ''; };
  // a computer (or a tablet): a centred dialog (the CSS below) that grows in place and fades, instead of the rise
  const dialog = $derived(!full && matchMedia('(min-width: 800px)').matches && !document.documentElement.hasAttribute('data-ntabs'));
  $effect(() => { overlay.title = title; overlay.icon = icon; overlay.card = !full; });

  let panel: HTMLDivElement;
  let scrim: HTMLDivElement;
  let body: HTMLDivElement;
  let foot = $state<HTMLDivElement>();
  // the floating footer's height: the body runs under it by that much. Its exact box (a label's line is 20.4 px): a
  // rounded one left the body's end on a fraction of a pixel, and the text at the scroll's end drawn a shade differently
  let footBox = $state<ResizeObserverSize[]>();
  const footH = $derived(footBox?.[0]?.blockSize ?? 0);
  // a footer with nothing in it yet (the event sheet's island comes a frame after the sheet) or at all. Counted here, not
  // by `.foot:not(:has(*))`: that kept the footer hidden until the browser matched the selector again, which on an iPhone
  // at times never came once the island was in (no button to sign up with, the body running to the screen's very bottom)
  let bare = $state(true);
  $effect(() => {
    if (!foot) return;
    const see = () => (bare = !foot!.childElementCount);
    const mo = new MutationObserver(see);
    mo.observe(foot, { childList: true });
    see();
    return () => mo.disconnect();
  });
  let room: HTMLDivElement;
  let gone = false;
  const born = performance.now();
  let scrolled = $state(false);
  // Keep the covered sheet's lighting still. Entrance animations must finish so their content is visible on Back.
  const under = $derived(overlays.some((o) => o.id > overlay.id && !o.closing));
  // Behind a tall or full sheet at rest a sheet is never seen (the same edges or inside them): it paints nothing. Every
  // sheet left drawn under the top one held its GPU tiles, and Android ran out: Team, a member and their profile over
  // the Studio drew the profile's badge alone, black under it, stale pieces of the sheets below over it (Dec 22)
  const buried = $derived(overlays.some((o) => o.id > overlay.id && !o.closing && o.covers));
  const replaced = $derived(overlays.some((o) => o.replaces === overlay.id));
  const sharesScrim = $derived(replaces != null && overlays.some((o) => o.id === replaces && !o.closing));
  const statusPage = (node: HTMLElement) => statusLayer(node, 'page')?.destroy;
  const covers = () => { if (!gone && (tall || full) && !dialog) overlay.covers = true; };

  // the rise, and any height change after it, on one spring. The panel sits on the bottom edge, so a taller one would
  // put its top edge higher in one frame (details arriving after it opened: a person's card, a club); instead an added
  // offset holds the top edge where it was and lets it glide to its new place (FLIP), mid-rise or after. Its own
  // property (translate, added on), so the rise runs on untouched; the rise in pixels: a percentage of the height
  // would jump with it.
  let lift: Animation | null = null, height = 0;
  const quiet = () => full && shut && calm(); // it fades instead (kri.calm; the screen's own ground fades it in)
  const motion = () => ({ duration: quiet() || matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : tokens().slow, easing: tokens().easeSpring });
  // the first call comes after the browser's own layout and before the first paint: the rise starts there, with the
  // height already known (reading it at mount forced a layout of the whole sheet a step early)
  function resized() {
    if (gone) return;
    if (!lift) panel.style.opacity = '';
    const h = panel.offsetHeight, dh = h - height; // (its own height: mid-rise its box on the screen is still the tapped thing's)
    if (!lift && iris) {
      height = h; lift = irisOpen(panel, iris, overlay); lift.finished.then(covers, () => {});
      return;
    }
    if (!lift && dialog) {
      height = h; lift = panel.animate([{ opacity: 0, transform: 'translate3d(0,16px,0) scale(0.97)' }, { opacity: 1, transform: 'translate3d(0,0,0)' }], motion());
      return;
    }
    if (!lift && src && !calm() && (seed = tapped(panel, src))) {
      // opacity catches up fast: the sheet is whole before it has left the thing it came out of
      const ease = curve(tokens().easeSpring);
      height = h; rose = rising = true; lift = fly(seed, (u) => { const open = ease(u); return { open, solid: Math.min(1, open / 0.3) }; });
      lift.finished.then(() => { rising = false; landed(); covers(); }, () => {});
      return;
    }
    if (!lift) {
      height = h; lift = panel.animate([{ transform: `translate3d(0,${h + parseFloat(getComputedStyle(panel).bottom)}px,0)` }, { transform: 'translate3d(0,0,0)' }], motion()); // (from under the screen's edge: a floating sheet stands its gap above it)
      lift.finished.then(covers, () => {}); // (a cancelled rise: Back mid-way, it never covers)
      return;
    }
    height = h;
    if (kbTo) { free = freeAbove(); place(kbNow); } // taller or shorter with the keyboard up: its share of it again
    if (Math.abs(dh) < 2 || dragging || currentY) return;
    panel.animate([{ translate: `0 ${dh}px` }, { translate: '0 0' }], { ...motion(), composite: 'add' });
    // grown: the footer keeps its place on the screen's bottom edge while the top glides up (it rode down with the panel
    // and sprang back: the button jumped each time something arrived). The same offset the other way, on the same clock.
    // Shrunk: it rides with the panel, whose box clips it
    if (dh > 0) foot?.animate([{ translate: `0 ${-dh}px` }, { translate: '0 0' }], { ...motion(), composite: 'add' });
  }

  // ---- the keyboard (lib/state/keyboard): the box never follows it, what sits low rides up over it ----
  // A short sheet rises whole, as far as its top may go (iOS's own sheets); the rest of the keyboard (all of it for a
  // tall or full one) raises the footer over the body, which is clipped there and gets as much more room to scroll.
  // One tween on the keyboard's timing, retargeted as the steps come; inline styles on three boxes per frame, no
  // layout. A body whose end sat on its bottom edge (a chat, the assistant's greeting) keeps it there, above the footer.
  let kbNow = 0, kbFrom = 0, kbTo = 0, kbT0 = 0, kbEnd = 0, kbRaf = 0, free = 0, pinFrom = -1, pinMax = Infinity, natMax = 0, inFrom = 0, roomPx = 0, padB = 0;
  const innerOf = (k: number) => Math.max(0, k - free - padB); // how far the footer rides (the body's room)
  const freeAbove = () => (full ? 0 : roomAbove(panel));
  function setRoom(px: number) { if (px !== roomPx) { roomPx = px; body.style.setProperty('--kb-room', `${px}px`); } }
  function place(k: number) {
    const lift = Math.min(k, free), inner = k - lift;
    panel.style.translate = lift ? `0 ${-lift}px` : '';
    // the footer's bottom padding (the home bar's safe area and its margin) lies under the keyboard: the footer's
    // content lands right on the keyboard's top, not that far above it (the assistant's bar floated ~46 px high)
    const up = innerOf(k);
    if (foot) { foot.style.translate = up ? `0 ${-up}px` : ''; body.style.clipPath = inner ? `inset(0 0 ${inner}px)` : ''; }
    // pinned: rides along; else never past what the room will allow (going down, the scroll eases back instead of
    // jumping when the room goes at the end)
    const cap = natMax + up;
    if (pinFrom >= 0) body.scrollTop = Math.min(pinMax, cap, pinFrom + up - inFrom);
    else if (body.scrollTop > cap) body.scrollTop = cap;
  }
  function ride(k: number) {
    if (!panel || gone || k === kbTo) return;
    const rest = !kbTo && !kbNow;
    // measured as it starts to rise, with the sheet at rest; the footer's padding then holds still: Telegram iOS
    // reports a bottom safe area of 0 once its webview stops above the keyboard, and the bar sank by the home bar's 34 px
    if (rest) { free = freeAbove(); padB = foot ? parseFloat(getComputedStyle(foot).paddingBottom) || 0 : 0; if (foot) foot.style.paddingBottom = `${padB}px`; }
    // a step while it moves (iOS and Android may report the keyboard in parts) finishes the same motion, not a new one.
    // A rise from rest counts from a frame back: the keyboard's first frame shows with ours, ours must not show nothing
    const now = performance.now() - (rest ? 16 : 0), ms = matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : k > kbNow ? riseMs() : KB_MS;
    kbEnd = kbNow !== kbTo && kbEnd > now ? Math.max(kbEnd, now + 120) : now + ms;
    kbFrom = kbNow; kbTo = k; kbT0 = now; inFrom = innerOf(kbNow);
    // pinned: the body's end (the room's top) right on its visible bottom, the raised footer's top
    const end = room.getBoundingClientRect().top, edge = body.getBoundingClientRect().bottom - parseFloat(getComputedStyle(body).paddingBottom) - inFrom;
    pinFrom = Math.abs(end - edge) < 10 ? body.scrollTop : -1;
    // ...but where its start is in view (the greeting over the starters), the start stays in view: what doesn't fit
    // goes under the footer, as it did when the box shrank
    const lead = body.querySelector(':scope > :first-child > :first-child') ?? body.firstElementChild, top = body.getBoundingClientRect().top + parseFloat(getComputedStyle(body).paddingTop);
    const at = lead ? lead.getBoundingClientRect().top - top : -1;
    pinMax = at >= 0 ? body.scrollTop + at : Infinity;
    natMax = Math.max(0, body.scrollHeight - body.clientHeight - roomPx);
    setRoom(Math.max(inFrom, innerOf(k))); // the larger room while it moves, so the pinned scroll never meets the end
    cancelAnimationFrame(kbRaf);
    const step = (now: number) => {
      const x = Math.min(1, Math.max(0, (now - kbT0) / (kbEnd - kbT0))); // a frame's time can be from before the call
      place((kbNow = kbFrom + (kbTo - kbFrom) * kbEase(x)));
      if (x < 1) kbRaf = requestAnimationFrame(step);
      else { setRoom(innerOf(kbTo)); pinFrom = -1; if (!kbTo && foot) foot.style.paddingBottom = ''; }
    };
    kbRaf = requestAnimationFrame(step);
  }
  // a sheet under another one gives the keyboard back (the top one rides)
  $effect(() => { const k = under ? 0 : keyboard.h; untrack(() => ride(k)); });

  const swallow = (e: Event) => { e.stopPropagation(); e.preventDefault(); };
  // (by the opening's own clock: the page's may stand still or be another's; anywhere else on the sheet it is a tap of its own)
  // Where it did not grow out of the thing (reduced motion: it is whole at once), by its age
  const fresh = (e: MouseEvent) => (rose && lift ? lift.playState !== 'finished' && Number(lift.currentTime) < 350 : e.timeStamp - born < 350);
  const early = (e: MouseEvent) => { if (fresh(e) && Math.hypot(e.clientX - tap!.x, e.clientY - tap!.y) < 28) swallow(e); };
  function leave(fromY = 0) {
    if (gone) return;
    gone = true;
    overlay.covers = false; // the sheets under it show again before it slides away
    stop(); // Back can dismiss while a finger is still down; the leaving sheet must release its blocking move listener.
    // One movement: all that leaves or returns starts in this frame. The keyboard goes down with the sheet (it stood
    // until the sheet was gone, then went alone), the tab bar comes back under it (it rose after the sheet had left)
    if (editing() && panel.contains(document.activeElement)) (document.activeElement as HTMLElement).blur();
    chrome(true);
    // Back before layout, or a full-screen flight under calm(), completes at once or on a short fade.
    if (!lift || quiet()) {
      if (lift && kri.calm) kri.calm(panel, () => removeOverlay(overlay.id)); else removeOverlay(overlay.id);
      return;
    }
    // a leaving sheet takes no taps: its buttons are swallowed here, and the scrim's close finds it gone. Was: pointer-events
    // none on the panel and the scrim (a tap went through to what is under), but on iPhone a swipe that starts on a
    // pointer-events: none layer latches the scroll to the document (WebKit bug 222654): Back, a swipe at once within the
    // ~260 ms of the leave, and the tab under it (the Forum, from an author's avatar) stayed frozen until a switch of tab
    panel.addEventListener('click', swallow, true);
    barThrough(scrim);
    // Back can arrive mid-rise, before the sheet and its scrim have reached their resting positions.
    // A short sheet the keyboard had lifted leaves from where it stands: its lift is the first part of the way down (it
    // went down by its own height alone and was cut off in the air, the keyboard's height short of the screen's end),
    // and the keyboard goes down with it, not after it
    const up = Math.min(kbNow, free), at = document.activeElement as HTMLElement | null;
    if (up) { cancelAnimationFrame(kbRaf); panel.style.translate = ''; if (at && panel.contains(at)) at.blur(); }
    const from = lift.playState !== 'finished' && !iris ? getComputedStyle(panel).transform : `translateY(${fromY}px)`, start = up ? `translateY(${-up}px) ${from}` : from;
    const dim = getComputedStyle(scrim).opacity, seen = Number(getComputedStyle(panel).opacity);
    // how far open it stands: Back in the middle of the opening
    const ease = curve(tokens().easeSpring), was = rose && lift.playState !== 'finished' ? ease(Math.min(1, Number(lift.currentTime) / tokens().slow)) : 1;
    if (was < 0.01) { removeOverlay(overlay.id); return; } // nothing of it was seen yet
    // a pull let go is still on its spring: from where it stands (under the opening the pull was never seen)
    const off = rose && was === 1 ? new DOMMatrix(getComputedStyle(panel).transform).m42 : 0;
    if (iris && !fromY) {
      // out of a round button: back into it (the door, the assistant's drop), from the frame on screen (a pull closes as
      // a pull does, down from under the finger). The scrim is the closing's own: on its clock, from where it is, for as
      // long as the screen needs to get home; under the assistant's drop from rest it is simply gone (the screen's ground
      // covered it: the page comes out from under the drop in its own colours, never dimmed and brightening after)
      const c = irisShut(panel, iris, overlay), back = c.playbackRate < 0, left = back ? Number(c.currentTime) : Number(c.effect!.getComputedTiming().endTime) - Number(c.currentTime);
      scrim.animate([{ opacity: back || !iris.fly ? dim : 0 }, { opacity: 0 }], { duration: Math.max(1, left), fill: 'forwards' });
      c.onfinish = () => removeOverlay(overlay.id);
      return;
    }
    lift.cancel(); for (const a of parts) a.cancel();
    if (rose) { panel.style.transition = 'none'; panel.style.transform = ''; } // measured at rest
    // back into what was tapped, from where it stands, on the opening's clock and curve: the same path home. It is
    // solid until it is nearly there, then gives way to the thing itself. (A pull goes down from under the finger;
    // one let go before the sheet had opened goes home with it; there it goes even if the thing is gone by now: the way it came)
    const into = !rose ? null : was < 1 ? tapped(panel, src!) ?? seed : !fromY && !calm() ? tapped(panel, src!) : null;
    if (into) {
      rising = true;
      const a = fly(into, (u) => { const e = ease(u); return { open: was * (1 - e), solid: seen * (e < 0.8 ? 1 : (1 - e) / 0.2), dy: (off - up) * (1 - e) }; }, true);
      scrim.animate([{ opacity: dim }, { opacity: 0 }], { duration: tokens().slow, easing: tokens().easeSpring, fill: 'forwards' });
      a.onfinish = () => removeOverlay(overlay.id);
      return;
    }
    const h = panel.getBoundingClientRect().height;
    // from rest it gathers speed; let go in a pull it keeps the finger's (the leaving curve starts from a standstill: the
    // sheet stopped under the finger, then set off again)
    const pace = fromY ? `cubic-bezier(.3, ${(0.3 * Math.min(1, (Math.max(0, v) * tokens().base) / Math.max(1, h + 40 - fromY))).toFixed(3)}, 1, 1)` : tokens().easeIn;
    // reduced motion: it fades where it stands (it had opened without a slide and slid away all the same)
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const out = { duration: still ? tokens().fast : tokens().base, easing: still ? 'ease-out' : pace, fill: 'forwards' as const };
    const a = panel.animate(still ? [{ opacity: 1 }, { opacity: 0 }] : dialog && !fromY ? [{ transform: start }, { opacity: 0, transform: 'translate3d(0,12px,0) scale(0.98)' }] : [{ transform: start }, { transform: `translateY(${h + 40}px)` }], out);
    scrim.animate([{ opacity: dim }, { opacity: 0 }], out);
    a.onfinish = () => removeOverlay(overlay.id);
  }

  let chrome: (bar?: boolean) => void = () => {}; // gives the app's bars back (hideChrome)
  // back to rest on the sheet's own spring (a pull let go, a close turned back)
  function home() { panel.style.transition = `transform ${tokens().slow}ms ${tokens().easeSpring}`; panel.style.transform = 'translate3d(0,0,0)'; currentY = 0; }
  const guard = unsent(() => overlay, () => panel);

  $effect(() => {
    if (!overlay.closing) return;
    if (hold ? hold() : guard.typed()) {
      overlay.closing = false;
      home();
      (hold ? onhold : guard.ask)?.();
      return;
    }
    leave(currentY);
  });

  // ---- pull to close ----
  let startX = 0, startY = 0, currentY = 0, dragging = false, decided = false, lastY = 0, lastT = 0, v = 0;
  function onStart(e: TouchEvent) {
    stop(); // a pull whose end never came (the app left mid-pull) would hold this swipe
    if (gone || full || e.touches.length !== 1) return;
    const inBody = body.contains(e.target as Node);
    if (inBody && body.scrollTop > innerOf(kbNow)) return; // the list scrolls first (what the keyboard's room added is no scroll)
    if ((e.target as Element).closest?.('textarea, [role=slider]')) return; // a long text scrolls itself (dragging it closed the memo); a slider drags its own way
    startX = e.touches[0].clientX; startY = lastY = e.touches[0].clientY; lastT = performance.now(); v = 0;
    dragging = true; decided = false; currentY = 0;
    // blocking only while a pull may start: a passive scroll everywhere else (Android waited on every move, the scroll lagged)
    panel.addEventListener('touchmove', onMove, { passive: false });
  }
  const stop = () => { dragging = false; panel.removeEventListener('touchmove', onMove); };
  function onMove(e: TouchEvent) {
    if (!dragging) return;
    const y = e.touches[0].clientY, dy = y - startY;
    if (!decided) {
      const dx = e.touches[0].clientX - startX;
      if (Math.abs(dy) < 6 && Math.abs(dx) < 6) return;
      decided = true;
      if (dy < 0 || Math.abs(dx) > Math.abs(dy)) { stop(); return; } // upward: let the content scroll; sideways: a swipe of its own (a comment's reply)
      // a pull with the keyboard up drops it first, as native sheets do: the footer and the content go down with it
      // (the same ride as any blur) while the panel, all of it, follows the finger
      if (kbTo && panel.contains(document.activeElement)) (document.activeElement as HTMLElement).blur();
    }
    if (e.cancelable) e.preventDefault();
    const now = performance.now();
    v = (y - lastY) / Math.max(1, now - lastT); lastY = y; lastT = now;
    currentY = Math.max(0, dy);
    panel.style.transition = 'none';
    panel.style.transform = `translate3d(0,${currentY}px,0)`;
  }
  function onEnd() {
    if (!dragging) return;
    stop();
    if (!decided) return;
    if (currentY > 120 || v > 0.6) { haptic.soft(); close(overlay.id, true); return; }
    home();
  }

  // keyboard and screen readers: focus goes into the sheet as it opens (unless a field in it took it) and back to what
  // opened it when it goes (never to a text field: that would bring the keyboard up)
  onMount(() => {
    // opener: what the tap focused, when a stand-in field took the focus before the sheet mounted (the assistant)
    const from = opener ?? document.activeElement as HTMLElement | null;
    if (replaces != null) overlay.replaces = replaces;
    // a frame later: focus needs the sheet laid out, and at mount that was a whole extra layout inside the tap (the frame
    // lays it out anyway right after); a sheet closed within that frame has no panel any more (WebKit threw on it)
    requestAnimationFrame(() => { if (panel?.isConnected && !panel.contains(document.activeElement)) panel.focus({ preventScroll: true }); });
    const back = () => focusBack(from, iris);
    const ro = new ResizeObserver(resized);
    ro.observe(panel);
    panel.addEventListener('touchstart', onStart, { passive: true });
    panel.addEventListener('touchend', onEnd);
    panel.addEventListener('touchcancel', onEnd);
    panel.addEventListener('focusin', guard.focusin);
    // the second tap of a double tap lands on the sheet, which stands on the tapped thing from its first frame: not a tap on what is there
    // (and it is not drawn whole at rest in a frame before its first layout is told: it starts as that thing)
    if (src) { panel.addEventListener('click', early, true); panel.style.opacity = '0'; }
    chrome = hideChrome(false, full);
    return () => {
      stop();
      panel.removeEventListener('touchstart', onStart);
      panel.removeEventListener('touchend', onEnd);
      panel.removeEventListener('touchcancel', onEnd);
      panel.removeEventListener('focusin', guard.focusin);
      panel.removeEventListener('click', early, true);
      ro.disconnect(); cancelAnimationFrame(kbRaf); lift?.cancel(); // (an opening still on its way would land on a panel that is gone)
      kri.gone?.(panel); chrome();
      if (replaces == null) back(); else requestAnimationFrame(back); // the replaced sheet has to leave inert first
    };
  });
</script>

<!-- (the second tap of a double tap on what opened it lands on the new scrim: not a close) -->
<div class="scrim" class:shared={sharesScrim} bind:this={scrim} onclick={(e) => { if (e.timeStamp - born > 350) close(overlay.id, true); }} role="presentation"></div>
<div class="sheet" class:tall class:full class:hasfoot={!!footer} class:glassfoot class:bleed class:under class:buried={buried || replaced} class:rising inert={replaced} bind:this={panel} {@attach full ? statusPage : undefined} onkeydown={(e) => wrapTab(e, panel)} role="dialog" aria-modal="true" aria-label={heading || title || undefined} tabindex="-1" style:--foot-h="{footH}px">
  {#if !full}<div class="grip" aria-hidden="true"></div>{/if}
  <!-- the scroll edge: what scrolls up fades out under the top (the grip, the capsule) instead of running into it -->
  <!-- (past the keyboard's room: the assistant's greeting lifted over the keyboard is not "scrolled under the top") -->
  <div class="body scroll" data-kb-own class:scrolled bind:this={body} onscroll={() => { if (scrolled !== body.scrollTop > 2 + roomPx) scrolled = !scrolled; }}>
    {#if heading != null}<header class="hd"><h2 class="hdt">{heading}</h2>{#if actions}<span class="hda">{@render actions()}</span>{/if}</header>{/if}
    {@render children()}
    <div class="kbroom" bind:this={room} aria-hidden="true"></div>
  </div>
  {#if footer}<div class="foot" class:bare bind:this={foot} bind:borderBoxSize={footBox}>{@render footer()}</div>{/if}
</div>

<style>
  .scrim { position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--scrim); animation: fade var(--t-base) ease-out both; }
  /* The earlier sheet's scrim stays in place on both sides of Back. This one still catches taps. */
  .scrim.shared { background: transparent; }
  /* A partial sheet floats: --gap clear of the screen's sides and bottom, every corner round; its content keeps the page's
     column (the gutter less the gap). Never above the capsule: outside Telegram the top band is 0, the capsule still takes 46 px. */
  .sheet {
    --gap: 6px;
    position: absolute; left: var(--gap); right: var(--gap); bottom: var(--gap); z-index: var(--z-sheet);
    max-width: 560px; margin: 0 auto; max-height: calc(100% - max(var(--top), 48px) - 10px - var(--gap));
    /* as tall as its content, up to the next whole pixel: it stands on the bottom edge, so a height of 723.7 px put its top,
       and every layer inside it, on a fraction, and Chromium at times drew the words half a pixel off, soft (a profile, one
       opening in three). Engines without calc-size() (WebKit) keep the plain height */
    height: calc-size(auto, round(up, size, 1px));
    display: flex; flex-direction: column; overflow: hidden; overflow: clip; /* clip: the browser's reveal of a focused field must not scroll the panel */
    border-radius: calc(var(--r-xl) + var(--gap));
    background: var(--sheet);
    box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4);
    will-change: transform;
  }
  .under { --sheet-loop: paused; }
  .buried { visibility: hidden; }
  .under, .under :global(*) { --gx: 0 !important; --gy: 0 !important; }
  /* one that takes the screen stands on its bottom edge: its own colour runs on 80 px below it (off screen at rest), so
     lifted for a moment (shorter content gliding to its new height, the keyboard's ride) it never shows the page there */
  .tall { --gap: 0px; height: calc(100% - max(var(--top), 48px) - 10px); border-radius: var(--r-xl) var(--r-xl) 0 0;
    box-shadow: inset 0 1px 0 var(--line-2), 0 80px 0 var(--sheet), var(--elev-4); }
  /* out of a tapped thing or back into it (ui/rise.ts) the panel's box is stretched, through the door it is small in mid-air: no block of its colour under it */
  .tall.rising, .tall:global(.door-on) { box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4); }
  .sheet:focus { outline: none; }
  /* a computer (or a tablet): a sheet short of the whole screen is a dialog in the middle, every corner round, as far
     below the bar as it is above the bottom; its grip stays as room, unseen (a mouse doesn't pull) */
  @media (min-width: 800px) {
    :global(html:not([data-ntabs])) .sheet:not(.full) { top: 0; bottom: 0; margin: auto; height: fit-content;
      max-height: calc(100% - 2 * (var(--head-bottom) + 12px)); border-radius: calc(var(--r-xl) + 6px);
      box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4); }
    :global(html:not([data-ntabs])) .sheet.tall:not(.full) { height: min(calc(100% - 2 * (var(--head-bottom) + 12px)), 880px); }
    :global(html:not([data-ntabs])) .sheet:not(.full) .grip { opacity: 0; }
    /* a whole-screen one keeps its words in the page's column (DMP's registry opened wide takes the window: data-wide) */
    :global(html:not([data-ntabs], [data-wide])) .full .body { padding-inline: max(var(--gutter), calc((100% - 600px) / 2)); }
  }
  .full { --gap: 0px; top: 0; height: auto; max-height: none; max-width: none; border-radius: 0; background: var(--glow), var(--bg); box-shadow: none; }
  .full .body { padding-top: var(--page-top); }
  .grip { position: relative; flex: none; width: 38px; height: 5px; border-radius: var(--r-full); background: var(--line-2); margin: 8px auto 4px; }
  /* a picture at the very top: the grip over it (white, a shadow under it: any picture), the body from the sheet's edge */
  .bleed .grip { position: absolute; left: 50%; top: 0; z-index: 1; margin-left: -19px; background: rgba(255, 255, 255, 0.72); box-shadow: 0 0 6px rgba(0, 0, 0, 0.35); pointer-events: none; }
  .bleed .body { padding-top: 0; }
  /* isolate: the body now runs under the footer, and a z-index inside it (a card's layers) must never rise over the islands */
  .body { position: relative; isolation: isolate; flex: 1; --pb: calc(var(--s-6) + var(--safe-bottom)); padding: 6px calc(var(--gutter) - var(--gap)) var(--pb); scroll-padding-bottom: calc(var(--kb-room, 0px) + var(--foot-h, 0px)); }
  /* (scroll-padding: a scrollIntoView to the end, the newest message, stops above the raised footer) */
  /* the keyboard's room to scroll: no height in the flow (a short sheet keeps its size), its box reaching that much past
     the end, the padding included, so the scroll goes exactly --kb-room further */
  .kbroom { height: calc(var(--kb-room, 0px) + var(--pb)); margin-bottom: calc(-1 * (var(--kb-room, 0px) + var(--pb))); pointer-events: none; }
  /* the footer is islands, not a bar (DESIGN.md): no strip, no border. It keeps its place in the flow, so the sheet is as
     tall as before, and the body runs on under it by its height (the margin and the padding cancel: nothing moves
     when the height is first measured); what scrolls there dissolves into the sheet's own colour, a soft edge with
     no blur. Taps between the islands reach the content. */
  .foot { position: relative; z-index: 1; flex: none; padding: var(--s-3) calc(var(--gutter) - var(--gap)) calc(var(--s-3) + var(--safe-bottom)); pointer-events: none; }
  .foot > :global(*) { pointer-events: auto; }
  /* a footer's one action is a compact centred pill around its label, not a bar (two side by side keep their row) */
  .foot > :global(.btn.full:only-child) { display: flex; width: fit-content; min-width: min(160px, 100%); max-width: 100%; margin-inline: auto; }
  .foot::before { content: ''; position: absolute; inset: calc(var(--s-5) * -1) 0 0; z-index: -1; pointer-events: none;
    background: linear-gradient(transparent, var(--sheet) 55%); }
  .full .foot::before { background: linear-gradient(transparent, var(--bg) 55%); }
  /* glassfoot: the footer is glass (the assistant's bar), so the words stay in sight under it and go only below it, at the screen's edge */
  .glassfoot .foot::before { top: 50%; background: linear-gradient(transparent, var(--bg)); }
  .glassfoot:not(.full) .foot::before { background: linear-gradient(transparent, var(--sheet)); }
  /* a footer with nothing in it (its {#if} false: a club I'm in) is nothing at all: never an empty band over the bottom */
  .foot.bare { display: none; }
  .hasfoot .body { --pb: calc(var(--s-4) + var(--foot-h, 0px)); margin-bottom: calc(var(--foot-h, 0px) * -1); }
  /* the scroll edge under the top: a mask on the body (the sheet is solid now, so on Android too) */
  .scrolled { -webkit-mask-image: linear-gradient(transparent, black 18px); mask-image: linear-gradient(transparent, black 18px); }
  .full .scrolled { -webkit-mask-image: var(--edge-mask); mask-image: var(--edge-mask); } /* a whole page: the tabs' own edge */
  /* the heading row: the title wraps (a long word at its soft hyphen or the edge), the actions keep their place */
  .hd { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--s-3); margin: var(--s-1) 2px var(--s-4); }
  .hdt { min-width: 0; padding-top: 8px; font: var(--type-section); letter-spacing: var(--track-section); overflow-wrap: break-word; }
  .hda { flex: none; display: inline-flex; gap: var(--s-2); }
  @keyframes fade { from { opacity: 0; } to { opacity: 1; } }
</style>
