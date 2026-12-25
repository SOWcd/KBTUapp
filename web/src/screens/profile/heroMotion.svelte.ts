import { tick, untrack } from 'svelte';
import { api, type PersonCard } from '../../lib/api';
import { hero, lookOf } from '../../lib/awards';
import { session } from '../../lib/state/session.svelte';
import { chunks, warm } from '../../lib/state/openers';
import { say, overlays, moment, backTo } from '../../lib/state/ui.svelte';
import { t } from '../../lib/i18n/index.svelte';
import { haptic, tg } from '../../lib/tg';
import { calm } from '../../ui/fold';
import { burst } from '../../ui/burst';
import { motion } from '../../ui/motion';
import { pickTurn, sway, TURN, turnFrames } from '../../ui/turn';
import SettingsMode from './SettingsMode.svelte';

// Each mounted hero owns its animation state and effects; getters keep props live across profile updates.
export function createHeroMotion(person: () => PersonCard, own: () => boolean, active: () => boolean) {
  const p = $derived(person());
  const mine = $derived(own());
  const live = $derived(active());
  // which turn (ui/turn.ts): ?turn=<name>, in Telegram the start link turn<name>; this device remembers
  const turn = (() => {
    let asked = new URLSearchParams(location.search).get('turn') ?? /^turn(\w+)$/.exec(tg.startParam)?.[1] ?? null;
    try { if (asked) localStorage.setItem('kbtu.turn', asked); else asked = localStorage.getItem('kbtu.turn'); } catch { /* blocked: the link alone */ }
    return pickTurn(asked);
  })();
  // the club badge they picked (a skin; picked in Me's settings), else the KBTU one
  const look = $derived(lookOf(p)); // the lanyard picked
  // the one on show: it trails `look` while a new one is put on, so the old face turns away before the new one shows
  let face = $state(untrack(() => look));
  // while a new lanyard waits to turn on (change), the card on show keeps its own role line: the skin it was drawn with
  let was = $state(untrack(() => p.skin));
  const h = $derived(hero(look === face ? p : { ...p, skin: was }, mine));
  // a damped pendulum from the strap's top, like a badge let go (WAAPI frames from the formula, not keyframes by hand)
  const frames = Array.from({ length: 41 }, (_, f) => {
    const s = (f / 40) * 1.4;
    return { transform: `rotate(${f === 40 ? 0 : (-6 * Math.exp(-2.8 * s) * Math.cos(7.5 * s)).toFixed(2)}deg)` };
  });
  let swing: HTMLDivElement;
  // it swings in each time its screen opens (not only when the app opens), never on scroll
  $effect(() => { if (live) untrack(() => { if (due()) later(); else if (!calm()) swing.animate(frames, { duration: 1400 }); }); });
  // signed in from Profile itself: the sign-in sheet is still closing over it, so the drop waits for a free screen
  const later = () => { if (!overlays.some((o) => !o.closing)) { arrive(); return; } swing.style.opacity = '0'; moment(arrive); };
  // the one wow of the first run (onboarding plan): the first Profile open after the sign-in, the badge drops in
  // from above with its number (Unlock's medal curve), lands with a haptic and a burst, then swings as always; one toast.
  // Due: "First 500" not yet celebrated (it has no Unlock of its own), or the sign-up's mark (LoginSheet: past 500)
  function due(): boolean {
    const me = session.me;
    if (!mine || !me || p.id !== me.id || p.no == null) return false;
    let mark = false;
    try { mark = localStorage.getItem('kb-arrive') === String(me.id); localStorage.removeItem('kb-arrive'); } catch { /* blocked */ }
    return mark || !!me.unlocked?.some((x) => x.code === 'first50');
  }
  function arrive() {
    swing.style.opacity = '';
    const award = session.me?.unlocked?.find((x) => x.code === 'first50');
    if (award) void api.markUnlocked(award.code, award.level).then((r) => { if (session.me) session.me = { ...session.me, unlocked: r.unlocked }; }).catch(() => {});
    const land = () => { if (!swing) return; const r = swing.getBoundingClientRect(); // the profile closed before it landed: no toast or burst elsewhere
      haptic.ok(); burst(false, { x: r.left + r.width / 2, y: r.top + r.height / 2 }); say(t(p.no! <= 500 ? 'me.arrived' : 'me.arrivedNo', { no: h.no }), 'party_popper_3d'); };
    if (calm()) { land(); return; }
    swing.animate([{ transform: 'translateY(-70vh) rotate(-12deg)', opacity: 0 }, { transform: 'translateY(0) rotate(5deg)', opacity: 1, offset: 0.68 },
      { transform: 'none' }], { duration: 880, easing: 'cubic-bezier(.2,.9,.25,1)' }).onfinish = () => swing?.animate(frames, { duration: 1400 });
    setTimeout(land, 600);
  }
  // the lanyard's own motion (LanyardBand's loops) runs only while the card is on screen and its tab open: a hidden tab
  // and a card scrolled away would animate for nobody
  let seen = $state(true);
  // and while a full-screen overlay (one with a mark in the capsule: the QR, the map) covers my card. Not Me's settings:
  // they have a mark too but open under the card, which stays in sight (the tilted card snapped flat
  // and its loops froze on the tap, a twitch)
  const covered = $derived(mine && overlays.some((o) => !o.closing && o.icon && o.component !== SettingsMode));
  // the page pulled down past its top (iOS's rubber band, the only place a scroll goes below 0): the strap is longer
  // than it shows at rest (Hero .more), so the badge hangs from under the capsule, never from a cut end. One flip of a
  // class as the pull begins and ends: what moves is the page itself
  let pulled = $state(false);
  $effect(() => {
    const io = new IntersectionObserver(([e]) => (seen = e.isIntersecting));
    io.observe(swing);
    const page = swing.closest('.scroll');
    const pull = () => { const on = page!.scrollTop < 0; if (on !== pulled) pulled = on; };
    page?.addEventListener('scroll', pull, { passive: true });
    return () => { io.disconnect(); page?.removeEventListener('scroll', pull); };
  });
  // a new lanyard put on: the badge turns edge-on on its strap, the new face is put on there (a line, so the redraw
  // is never seen moving) and it comes round. The light is the shade's opacity alone (lanyard.css): a gradient animated
  // between two pictures was repainted on every frame.
  let spinning = false, shade: HTMLElement;
  // the edge's speed matched: TURN ends at slope 2 over 170 ms, LAND starts at slope 4.67 over 400 ms, both ~1.05 deg/ms (240+560 ms is too slow)
  const TURN_OUT = 'cubic-bezier(.4, 0, .75, .5)', LAND = 'cubic-bezier(.12, .56, .25, 1)';
  function spin(to: typeof look, sk: typeof was) {
    spinning = true;
    const out = swing.animate([{ transform: 'none' }, { transform: 'rotateY(90deg)' }], { duration: 170, easing: TURN_OUT, fill: 'forwards' });
    const dark = shade.animate([{ opacity: 0 }, { opacity: 0.55 }], { duration: 170, easing: TURN_OUT, fill: 'forwards' });
    out.onfinish = async () => {
      face = to;
      was = sk;
      haptic.soft();
      await tick();
      requestAnimationFrame(() => {
        if (!swing) return; // the profile closed mid-turn (a sheet's hero, Back): nothing left to land
        const back = swing.animate([{ transform: 'rotateY(-90deg)' }, { transform: 'none' }], { duration: 400, easing: LAND });
        out.cancel();
        dark.cancel();
        shade.animate([{ opacity: 0.55 }, { opacity: 0 }], { duration: 400, easing: LAND });
        back.onfinish = () => { spinning = false; if (!swing) return; if (untrack(() => look) !== face) change(); };
      });
    };
  }
  // the card's back: a real two-sided badge. A tap turns it half a turn on its strap (ui/turn.ts: one damped spring
  // drives the card, the strap, the clip and the light, so the turn has no seams); the back carries my QR big enough to
  // scan on the card. A tap on the code opens the full-screen one (MyQr), which grows out of it; a tap elsewhere on the
  // back, or Back, turns it face on. The resting pose is the class (.flipped), the motion only a WAAPI layer over it, so
  // a cancelled or interrupted turn always lands face on or back on, never edge-on.
  let flipped = $state(false), side = $state(false), card: HTMLDivElement, bshade = $state<HTMLElement>(), strap: HTMLDivElement, clipEl: HTMLDivElement; // the back is mine only
  let glint: HTMLElement, bglint = $state<HTMLElement>();
  let turning: Animation[] = []; // this turn's own animations (the art's loops under the card are not ours to reverse)
  // the back draws the lanyard's art a second time: it is mounted once the face is up and the page idle, not in the
  // profile's first frame (a tap before that mounts it with the turn)
  let backed = $state(false);
  $effect(() => {
    if (!mine || untrack(() => backed)) return;
    const idle = window.requestIdleCallback ?? ((f: () => void) => setTimeout(f, 300)), stop = window.cancelIdleCallback ?? clearTimeout;
    const id = idle(() => (backed = true), { timeout: 1500 });
    return () => stop(id);
  });
  function flip(to: boolean) {
    if (flipped === to) return;
    if (spinning) {
      // a turn under way (Back right after "show my QR"): it goes back from where it is, never lost; a lanyard's
      // change (no turn of the card) still has the badge to itself
      if (turning.length) { flipped = side = to; haptic.soft(); turning.forEach((a) => a.reverse()); }
      return;
    }
    backed = true;
    haptic.soft();
    flipped = to;
    side = to; // the class at rest; while turning, the animations below hold each side's visibility until the edge
    if (calm()) return;
    spinning = true;
    const badge = card.querySelector<HTMLElement>('.badge')!, back = card.querySelector<HTMLElement>('.back')!;
    const [gone, come] = to ? [badge, back] : [back, badge];
    if (turn === 'fold') {
      // no depth: the card gives a little and springs back, the side under the finger dissolves into the other
      const m = motion(), o = { duration: m.spring };
      turning = [
        card.animate([{ scale: '1' }, { scale: '0.955', offset: 0.3, easing: m.easeBounce }, { scale: '1' }], { ...o, easing: 'ease-out' }),
        gone.animate([{ visibility: 'visible', opacity: 1 }, { visibility: 'visible', opacity: 0, offset: 0.4 }, { visibility: 'hidden', opacity: 0, offset: 0.4 }, { visibility: 'hidden', opacity: 0 }], o),
        come.animate([{ opacity: 0 }, { opacity: 0, offset: 0.15 }, { opacity: 1, offset: 0.6 }, { opacity: 1 }], o),
      ];
    } else {
      const { ms, zeta, back: z } = TURN[turn], f = turnFrames(to, zeta, z), o = { duration: ms };
      const show = (el: HTMLElement, a: string, b: string) => el.animate([{ visibility: a }, { visibility: a, offset: f.edge }, { visibility: b, offset: f.edge }, { visibility: b }], o);
      turning = [
        card.animate(f.card, o), strap.animate(f.hang, o), clipEl.animate(f.hang, o),
        show(gone, 'visible', 'hidden'), show(come, 'hidden', 'visible'),
        shade.animate(f.shade, o), bshade!.animate(f.shade, o), (to ? bglint! : glint).animate(f.glint, o),
      ];
      if (turn === 'swing') turning.push(swing.animate(sway(to ? 1 : -1), { duration: 1200 }));
    }
    const mineNow = turning, done = () => { if (turning !== mineNow) return; turning = []; spinning = false; };
    // the longest of them ends the turn (reversed, each ends when it is back at its start)
    void Promise.allSettled(mineNow.map((a) => a.finished)).then(done);
  }
  function toBack() {
    warm(chunks.myQr); // fetch the large pass while the small badge turns
    flip(true);
  }
  function cardTap(e: MouseEvent) {
    if (!(e.target as Element).closest('button')) toBack(); // the photo, the seal and the QR key have their own
  }
  function backTap(e: MouseEvent) {
    if (!(e.target as Element).closest('button')) flip(false); // the code opens the full-screen one
  }
  // Back turns it face on; leaving the screen does too, at once
  $effect(() => {
    if (!flipped) return;
    const f = () => flip(false);
    backTo.fn = f;
    return () => { if (backTo.fn === f) backTo.fn = null; };
  });
  $effect(() => { if (!live) untrack(() => { if (flipped) { turning.forEach((x) => x.cancel()); flipped = side = false; } }); });
  $effect(() => {
    if (look === untrack(() => face)) { was = p.skin; return; }
    if (spinning) return;
    untrack(change);
  });
  // a new lanyard waits, the old one on show, until its pictures are decoded (it put itself together piece by
  // piece as they came): its art is drawn unseen (.prep), each <img> decoded and each CSS picture fetched, at most WAIT_MS
  // on a slow network; then it turns on. The first card doesn't wait: it is drawn as it is
  const WAIT_MS = 1500;
  let next = $state<typeof look | null>(null), prep = $state<HTMLElement>();
  async function change() {
    spinning = true;
    const to = look, sk = p.skin;
    next = to;
    await tick();
    const urls = new Set<string>(), waits: Promise<unknown>[] = [];
    for (const el of prep ? [prep, ...prep.querySelectorAll('*')] : []) {
      if (el instanceof HTMLImageElement) waits.push(el.decode());
      for (const ps of [null, '::before', '::after']) for (const m of getComputedStyle(el, ps).backgroundImage.matchAll(/url\("?([^")]+)"?\)/g)) urls.add(m[1]);
    }
    for (const u of urls) { const im = new Image(); im.src = u; waits.push(im.decode()); }
    await Promise.race([Promise.allSettled(waits), new Promise((r) => setTimeout(r, WAIT_MS))]);
    next = null;
    if (calm()) { face = to; was = sk; spinning = false; if (look !== to) change(); }
    else spin(to, sk);
  }

  return {
    turn, flip, toBack, cardTap, backTap,
    get face() { return face; },
    get h() { return h; },
    get seen() { return seen; },
    get covered() { return covered; },
    get pulled() { return pulled; },
    get flipped() { return flipped; },
    get side() { return side; },
    get backed() { return backed; },
    get next() { return next; },
    get swing() { return swing; }, set swing(value) { swing = value; },
    get strap() { return strap; }, set strap(value) { strap = value; },
    get card() { return card; }, set card(value) { card = value; },
    get shade() { return shade; }, set shade(value) { shade = value; },
    get glint() { return glint; }, set glint(value) { glint = value; },
    get bshade() { return bshade; }, set bshade(value) { bshade = value; },
    get bglint() { return bglint; }, set bglint(value) { bglint = value; },
    get clipEl() { return clipEl; }, set clipEl(value) { clipEl = value; },
    get prep() { return prep; }, set prep(value) { prep = value; },
  };
}
