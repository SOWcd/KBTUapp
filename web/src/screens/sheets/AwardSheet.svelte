<script lang="ts">
  // One award up close, full screen over a dimmed profile (a sheet's top cut the light behind the medal).
  // An achievement: the medal big with the tilt light, what it takes, the way to the next level and how rare every
  // level is; a secret one shows only its hint until earned. A badge: the event it came from. A seal: what it is.
  // Mine and earned: Share sends our bot's card (aw_<code>: the reader sees their own way to it).
  // ponytail: no earned date (nothing records it until the unlock moment ships).
  import { onMount } from 'svelte';
  import Check from '@lucide/svelte/icons/check';
  import { achHow, activistBars, artOf, awardTier, isCoin, isMedal, isMedallion, isRound, metalLetter, metalOf, variantHow, variantName, type ShelfItem } from '../../lib/awards';
  import { close, removeOverlay, hideChrome, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t, tn, type Key } from '../../lib/i18n/index.svelte';
  import { dayMonth } from '../../lib/time';
  import Share from '@lucide/svelte/icons/share';
  import { haptic, onAndroid, shareCard } from '../../lib/tg';
  import { shareInvite } from '../../lib/friends';
  import { loadMyCard } from '../../lib/state/lists';
  import { phrase } from '../../lib/state/data.svelte';
  import { glass, recenter } from '../../ui/glass';
  import Award from '../../ui/Award.svelte';
  import { paintCoinBack } from '../../ui/coinback';
  import MedalArt, { newBadge } from '../../ui/Medal.svelte';
  import { nameOf } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import Megaphone from '@lucide/svelte/icons/megaphone';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import { api, ApiErr } from '../../lib/api';
  import { locate } from '../../lib/locate';
  import { sheets } from '../../lib/state/sheets';
  import Medal from '@lucide/svelte/icons/medal';
  import BadgeCheck from '@lucide/svelte/icons/badge-check';
  import ShieldIcon from '@lucide/svelte/icons/shield'; // plain: a check reads as "verified"

  let { overlay, it, mine = false }: { overlay: Overlay; it: ShelfItem; mine?: boolean } = $props();
  const a = $derived(it.ach), b = $derived(it.badge);
  // a pill's tap: busy until it settles, a quiet error if it fails
  let sharing = $state(false), inviting = $state(false);
  async function act(busy: (on: boolean) => void, run: () => Promise<unknown>) {
    busy(true); haptic.tap();
    try { await run(); } catch { haptic.error(); say(t('common.error'), 'warning_3d'); } finally { busy(false); }
  }
  const shareIt = () => act((on) => (sharing = on), async () => { if (await shareCard({ kind: 'aw', code: a!.code })) say(phrase('say.shared'), 'party_popper_3d'); });
  // "Recruiter" is earned by my invite link: the link right here (no hunting for it on Me)
  const ref = $derived(mine && a?.code === 'referral' ? session.me?.referrals : null);
  const invite = () => act((on) => (inviting = on), () => shareInvite(() => (inviting = false)));
  // "Sunday at KBTU": the phone's location once, on a Sunday in Almaty, after its own yes; the server checks and forgets it
  const sunday = $derived(a?.code === 'sunday' && !a.level && !!session.me?.student);
  let finding = $state(false), agreed = false;
  async function here() {
    if (new Date(Date.now() + 5 * 3600_000).getUTCDay() !== 0) { haptic.warn(); say(t('sun.when'), 'spiral_calendar_3d'); return; }
    if (!agreed && !(agreed = await sheets.ask({ title: t('sun.consent'), text: t('sun.consentText'), ok: t('sun.allow'), cancel: t('common.cancel') }))) return;
    await act((on) => (finding = on), async () => {
      const at = await locate();
      const sorry = (k: Key) => { haptic.warn(); say(t(k), 'pleading_face_3d'); };
      if (typeof at === 'string') return sorry(at === 'denied' ? 'sun.denied' : 'sun.noFix');
      try {
        const r = await api.sundayHere(at);
        if (session.me) session.me = { ...session.me, unlocked: r.unlocked };
        haptic.ok(); close(overlay.id); sheets.celebrate(); void loadMyCard();
      } catch (e) {
        const k = e instanceof ApiErr ? `${e.code} ${e.message}` : '';
        if (k === 'conflict accuracy') sorry('sun.weak');
        else if (k === 'conflict outside') sorry('sun.outside');
        else if (k === 'rate_limited sunday') sorry('sun.limit');
        else if (k === 'closed sunday') sorry('sun.when'); // the phone's clock is wrong
        else throw e;
      }
    });
  }
  // Donation awards stay private; Chief activist's tier can out an anonymous writer
  const canShare = $derived(mine && !!a && a.level > 0 && !['supporter', 'activist', 'sponsor'].includes(a.code));
  // every level side by side under the progress: a tap shows that level's medal in the hero spot, a
  // tap on it again (or on mine) comes back to mine. The hero, its light and the line over the name follow it
  let peek = $state(0);
  const shown = $derived<ShelfItem>(peek && a ? { ...it, ach: { ...a, level: peek } } : it);
  const va = $derived(shown.ach);
  const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const calm = () => still() || document.documentElement.classList.contains('lowfx'); // reduced motion or power saving
  function look(level: number) {
    haptic.select();
    peek = level === peek || level === a?.level ? 0 : level;
    if (!still()) medal?.animate([{ transform: 'scale(0.9)', opacity: 0.6 }, { transform: 'none', opacity: 1 }], { duration: 320, easing: 'cubic-bezier(.2,.9,.25,1)' });
  }
  let seen = $state<string | null>(null); // a variant tapped to read what it means (null: mine)
  const hidden = $derived(!!a && a.secret && a.level === 0);
  const tiers = $derived(!!a && a.levels.length > 1);
  const next = $derived(a?.levels.find((l) => !l.reached));
  const activist = $derived(a?.code === 'activist');
  const sponsor = $derived(a?.code === 'sponsor');
  const barTier = $derived(peek || (a && next ? a.levels.indexOf(next) + 1 : a?.levels.length ?? 0));
  const bars = $derived(a && barTier ? activistBars(a, a.levels[barTier - 1]) : []);
  const pct = $derived(a && next ? Math.min(100, Math.max(3, (a.count / next.need) * 100)) : 100); // as the words say: 6 of 15
  const share = (x: number) => (x > 0 && x < 0.01 ? '<1' : String(Math.round(x * 100)));
  const tierOf = (i: number) => a ? awardTier(a, i + 1) : '';
  // nine levels ("Recruiter") made a table taller than the screen: five round the next one, the rest a tap away
  let all = $state(false);
  const ladder = $derived.by(() => {
    const ls = (a?.levels ?? []).map((l, i) => ({ ...l, i }));
    if (all || ls.length <= 6) return ls;
    const s = Math.max(0, Math.min((next ? a!.levels.indexOf(next) : ls.length - 1) - 2, ls.length - 5));
    return ls.slice(s, s + 5);
  });
  // the stage's light: the metal's own colour (one-level accent, bronze, silver, gold, legend; a drawn medal its metal);
  // none on a medal not earned yet. The rays and halo only behind a round one (a pin's corners stay clean)
  const GLOW = ['124, 77, 255', '224, 160, 106', '200, 210, 230', '255, 196, 80', '176, 124, 255']; // r, g, b: rgba() below (no color-mix on old iOS)
  const ROSE = '226, 152, 124'; // the performer's rose gold
  const STEEL = '120, 156, 204'; // the moderator's shield (ui/Shield)
  const DRAWN: Record<string, string> = { medal_init26_2: GLOW[3], medal_init26f_2: GLOW[2], medal_init26p_2: ROSE, medal_first500: GLOW[3] }; // a new art gets a new name: phones keep the old file for hours
  // the 3D medal's ribbon, stripes left to right (r, g, b): its own palette per drawn medal, else its metal on deep blue
  const GOLD = '214, 170, 72', SILVER = '206, 212, 224', NAVY = '18, 22, 82', VIOLET = '62, 32, 146', ROYAL = '30, 64, 196', WHITE = '238, 240, 246', AMETHYST = '88, 34, 150';
  const band = (m: string, e: string) => [m, e, e, WHITE, e, e, m, e, e, WHITE, e, e, m]; // the initiation's: metal, enamel, white
  const VIOLETS = [GOLD, VIOLET, VIOLET, NAVY, NAVY, GOLD, NAVY, NAVY, VIOLET, VIOLET, GOLD]; // First 500's
  const RIBBON: Record<string, string[]> = { medal_init26p_2: band(ROSE, AMETHYST), medal_init26_2: band(GOLD, ROYAL), medal_init26f_2: band(SILVER, ROYAL), medal_first500: VIOLETS };
  // review only (?badges=1, ui/Medal): an enamel badge is its own 3D object (ui/badge3d, a lazy chunk): no coin's disc
  // round it; the still picture shows until its first frame, and stays without WebGL
  const enamel = $derived(!!a && a.level > 0 && newBadge(a.code));
  const round = $derived(a ? isRound(a) : !!it.founder || !!it.idea); // a pin is a shield: no coin's edge, no rays
  const glow = $derived(it.staff ? (it.staff === 'admin' ? GLOW[3] : STEEL) : it.founder || it.idea ? GLOW[0] : !va || !va.level ? '' : DRAWN[artOf(va)] ?? (isMedallion(va) && !tiers ? GLOW[va.code === 'club_founder' ? 2 : 3] : tiers ? GLOW[metalOf(va.level, va.levels.length) + 1] : GLOW[0]));
  // the coin's edge (a real coin): its metal; the seals' silver rim, the idea's blue. None on a medal
  // not earned yet: its face is see-through, the edge would show through it
  const edge = $derived(!round || !glow ? '' : it.founder ? GLOW[2] : it.idea ? '47, 91, 234' : glow);
  const lit = $derived((round || !!it.staff) && !!glow); // a shield stands in the light as a coin does, without its edge
  const SIZE = 220;
  // the edge: one band of flat facets round the coin, each a small plane square to the face across the whole thickness
  // (stacked discs read as moiré stripes edge-on). Each carries its place on the circle: the light from above is baked
  // in (--d), the turn's light follows --spin/--gx in CSS (--c)
  const FACETS = 32, THICK = 23; // ~10% of the 220 px coin, a real coin's thickness; 32: the outline stays within 0.5 px of the circle
  const EDGE = Array.from({ length: FACETS }, (_, i) => {
    const a = (i * 2 * Math.PI) / FACETS;
    return { i, a: (i * 360) / FACETS, c: +Math.cos(a).toFixed(4), d: +(0.34 + 0.2 * Math.sin(a)).toFixed(3) }; // y down: the top (sin -1) lightest
  });
  const APO = (SIZE / 2) * Math.cos(Math.PI / FACETS); // the corners on the face's circle
  const FACET = 2 * APO * Math.tan(Math.PI / FACETS) + 1; // +1: neighbours overlap half a pixel, no hairline between them
  // Android: the CSS coin's composited 3D planes, re-rastered on every tilt step, overran the WebView's GPU (the coin
  // and the capsule's title flickered). There it is one flat layer that tilts; the 3D (three.js) medals keep their spin.
  // ponytail: no edge on Android; the facet band (32 small planes, not the old 22 full discs) is the upgrade to try there
  const layered = $derived(!!edge && !onAndroid && !enamel);
  // a drawing's back (ui/Medallion): the coins' reverse struck in its own metal. The rest (the coins without WebGL, the
  // seals) keep the mirrored face
  const drawn = $derived(!!va?.level && isMedallion(va));
  const rim = $derived(!drawn ? undefined : va!.levels.length > 1 ? metalLetter(va!) : va!.code === 'club_founder' ? 's' : 'g');
  let backCanvas = $state<HTMLCanvasElement>();
  $effect(() => { if (backCanvas) paintCoinBack(backCanvas, rim ?? 'g'); });

  // a finger turns the coin round its upright axis, a flick spins it past its back, then it settles face up (Apple's
  // award view); on top of the tilt. --spin is written straight on .big: no re-render per frame
  let big = $state<HTMLSpanElement>();
  let spin = 0, vel = 0, raf = 0, drag: { x: number; a: number; t: number; id: number } | null = null;
  const put = () => big?.style.setProperty('--spin', spin.toFixed(2) + 'deg');
  function coast() {
    if (Math.abs(vel) > 0.35) { spin += vel; vel *= 0.955; }
    else {
      const to = Math.round(spin / 360) * 360; // the nearest face-up
      spin += (to - spin) * 0.14;
      if (Math.abs(to - spin) < 0.2) { spin = 0; vel = 0; put(); raf = 0; return; }
    }
    put(); raf = requestAnimationFrame(coast);
  }
  function grab(e: PointerEvent) {
    if (!edge || (onAndroid && !gl) || (enamel && !gl) || calm()) return;
    cancelAnimationFrame(raf); raf = 0;
    drag = { x: e.clientX, a: spin, t: e.timeStamp, id: e.pointerId }; vel = 0;
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  }
  function move(e: PointerEvent) {
    if (!drag || e.pointerId !== drag.id) return;
    const was = spin;
    spin = drag.a + (e.clientX - drag.x) * 0.9; // 0.9 deg a pixel: a swipe across the coin is about half a turn
    const dt = Math.max(1, e.timeStamp - drag.t);
    vel = ((spin - was) / dt) * 16.7; drag.t = e.timeStamp; // deg a frame
    put();
  }
  function drop() {
    if (!drag) return;
    drag = null; vel = Math.max(-40, Math.min(40, vel));
    if (Math.abs(vel) > 6) haptic.tap();
    raf = requestAnimationFrame(coast);
  }
  // a drawn coin (the 2026 initiation's) is a real 3D coin: WebGL, three.js in its own lazy chunk. The flat art shows
  // until the first frame is drawn, and stays without WebGL, under power saving or reduced motion.
  // ponytail: the tier medals and seals keep the CSS coin; a canvas-painted face for them is the upgrade
  const art = $derived(!enamel && round && a && a.level && artOf(a).startsWith('medal_') ? artOf(a) : '');
  let gl = $state<'' | 'wait' | 'on'>('');
  // another level's coin tapped in the row (Early bird): the 3D coin is mine, so that one shows flat in its place
  const peeked = $derived(!enamel && !!gl && !!va && artOf(va) !== art);
  let off3d = false; // the badge was mounted once: the next level's comes at once
  let landed = $state(true); // the 3D entrance: the light behind fades up as the medal arrives
  const tiltOf = (k: string) => parseFloat(stage?.style.getPropertyValue(k)) || 0; // glass.ts writes --gx/--gy here
  // the line over the name: the event a medal is from, else the level reached; a badge: its club and day
  const kicker = $derived(a?.code === 'init26' ? (a.variant ? t('aw.init26', { variant: variantName(a.code, a.variant) }) : '') : va?.level && tiers ? t('aw.level', { tier: tierOf(va.level - 1) })
    : b ? `${nameOf(b.org)} · ${dayMonth(b.at)}` : '');

  // the enamel badge in the level shown (another level tapped in the row: that level's metal, on a new turn)
  $effect(() => {
    if (!enamel || !va) return;
    const o = { code: va.code, metal: va.levels.length > 1 ? metalLetter(va) : 'g', mark: va.levels.length > 1 ? awardTier(va, va.level) : '', size: SIZE, still: calm(),
      state: () => ({ x: tiltOf('--gx'), y: tiltOf('--gy'), spin }), watch: stage };
    let off: (() => void) | undefined, dead = false;
    // parsed once the scrim has faded in, as the 3D coin
    const timer = setTimeout(() => void import('../../ui/badge3d').then((m) => { if (!dead) { off = m.mountBadge(host, o); gl = 'on'; } }).catch(() => {}), off3d ? 0 : 300);
    off3d = true;
    return () => { dead = true; clearTimeout(timer); off?.(); };
  });

  $effect(() => { overlay.title = it.ach ? t(isMedal(it.ach) || isCoin(it.ach) ? 'cap.achievement' : 'cap.badge') : it.staff ? t('cap.staff') : t('cap.badge');
    overlay.icon = it.ach ? Medal : it.staff ? ShieldIcon : BadgeCheck; });

  // the entry pop runs on .pop, the tilt on .big inside it: a WAAPI transform on the tilted element itself hid the tilt
  // for the whole 620 ms and then jumped
  let medal: HTMLSpanElement, scrim: HTMLDivElement, wrap: HTMLDivElement, host: HTMLSpanElement, stage: HTMLDivElement, gone = false;
  let chrome = () => {}; // gives the tab bar and the capsule back (hideChrome)
  onMount(() => {
    let off: (() => void) | undefined, dead = false;
    if (art && edge && !calm()) {
      gl = 'wait'; landed = false;
      // three.js is parsed once the scrim has faded in (its parse took frames from the opening on Android)
      new Promise((ok) => setTimeout(ok, 300)).then(() => (dead ? Promise.reject() : import('../../ui/coin3d')))
        .then((m) => m.mountCoin(host, { src: `emoji/${art}.webp`, tint: edge, ribbon: RIBBON[art] ?? [edge, NAVY, NAVY, edge, NAVY, NAVY, edge], size: SIZE, state: () => ({ x: tiltOf('--gx'), y: tiltOf('--gy'), spin }), watch: stage, onLand: () => { landed = true; haptic.soft(); } }))
        .then((f) => { if (dead) f(); else { off = f; gl = 'on'; } })
        .catch(() => { gl = ''; landed = true; }); // no WebGL: the flat medal
    }
    recenter(); // it opens face on, however the phone is held (lying on his side it opened turned away)
    haptic.soft();
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 280, easing: 'ease-out' });
    if (!still()) {
      if (!gl) medal.animate([{ transform: 'scale(0.55) rotate(-14deg)', opacity: 0 }, { transform: 'scale(1.06) rotate(3deg)', opacity: 1, offset: 0.62 }, { transform: 'none' }],
        { duration: 620, easing: 'cubic-bezier(.2,.9,.25,1)' });
      wrap.querySelector('.shade')?.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 620, easing: 'ease-out' });
      // every line under the medal comes up in its turn, whatever it is: the ones left out of the wave (the day it
      // was earned, a streak, the top count) stood there alone from the first frame. The last lands with the medal
      const lines = [...wrap.querySelectorAll('.page > :not(.stage)')], gap = Math.min(60, 220 / lines.length);
      for (const [i, el] of lines.entries())
        el.animate([{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }], { duration: 400, delay: i * gap, easing: 'cubic-bezier(.2,.9,.25,1)', fill: 'backwards' });
    }
    chrome = hideChrome();
    return () => { dead = true; cancelAnimationFrame(raf); off?.(); chrome(); };
  });
  function leave() {
    if (gone) return;
    gone = true;
    // the tab bar comes back in the frame the award starts to go (hideChrome's `under`: the capsule keeps its place
    // until it has gone), not once it has gone; the medal and the dark behind it leave on one clock and one curve
    const whole = chrome;
    chrome = hideChrome(true); whole();
    const o = { duration: 200, easing: 'ease-in', fill: 'forwards' } as const;
    wrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'scale(0.96)' }], o);
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], o).onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="scrim veil" class:flat={onAndroid && !!gl} bind:this={scrim} style:--glow={glow || GLOW[0]} onclick={() => leave()} role="presentation"></div>
<div class="wrap theme-dark" bind:this={wrap}>
  <div class="page">
  <div class="stage" bind:this={stage} class:dim={!landed} class:hangs={!!gl && !enamel} class:lit={lit} class:spins={layered || !!gl} style:--glow={glow} use:glass role="presentation" onpointerdown={grab} onpointermove={move} onpointerup={drop} onpointercancel={drop}>
    {#if lit}<span class="rays" aria-hidden="true"></span><span class="halo" aria-hidden="true"></span><span class="shade" aria-hidden="true"></span>{/if}
    <span class="pop" bind:this={medal}><span class="big" class:round class:coin={layered && !gl} class:flat={!!gl} style:--edge={edge || null} style:--fl={`${FACET.toFixed(2)}px`} style:--ap={`${APO.toFixed(2)}px`} style:--th={`${THICK}px`} bind:this={big}>{#if layered && !gl}{#each EDGE as f (f.i)}<i class="edge" style:--a={`${f.a}deg`} style:--c={f.c} style:--d={f.d}></i>{/each}<span class="back" class:struck={drawn} aria-hidden="true">{#if drawn}<canvas bind:this={backCanvas}></canvas><span class="shine"></span>{:else}<Award it={shown} size={SIZE} />{/if}</span>{/if}<span class="face" class:hid={!!gl && !peeked}><Award it={shown} size={lit ? SIZE : 176} deep />{#if !enamel}<span class="shine"></span>{#if round && glow}<span class="sweep"></span>{/if}{/if}</span></span><span class="gl" class:hid={peeked} bind:this={host}></span></span>
  </div>
  <h2 class="name">{it.name}</h2>
  {#if kicker}<p class="kick">{kicker}</p>{/if}

  {#if a}
    {#if a.now}<p class="tier">{tn('ach.streakNow', a.now)}</p>{/if}
    <p class="t-callout how">{seen ? variantHow(a.code, seen) : achHow(a)}</p>
    {#if a.org}<p class="t-foot got">{a.org.name}</p>{/if}
    {#if a.variants}
      <!-- one badge, its variants side by side: mine lit, the others dim; a tap tells what each one means -->
      <div class="vars">
        {#each a.variants as x (x.code)}
          <button class="var" class:have={x.have} class:mine={x.code === a.variant} class:on={x.code === (seen ?? a.variant)} onclick={() => { haptic.select(); seen = x.code === a.variant ? null : x.code; }}>
            <img src={`emoji/${x.emoji}.webp`} alt="" draggable="false" />
            <span>{variantName(a.code, x.code)}</span>
          </button>
        {/each}
      </div>
    {/if}
    {#if a.level && a.at && tiers}<p class="t-foot got">{t('aw.earned', { date: dayMonth(a.at) })}</p>{/if}
    {#if !hidden}
      {#if activist}
        {#if bars.length}
          <div class="prog multi">
            <p class="t-foot">{t('aw.level', { tier: tierOf(barTier - 1) })}</p>
            {#each bars as bar (bar.kind)}
              <div class="part">
                <div class="row"><b>{t(`ach.activist.${bar.kind}`)}</b><span class="num">{t('ach.progress', { count: bar.count, need: bar.need })}</span></div>
                <div class="bar"><span style:width={`${Math.min(100, 100 * bar.count / bar.need)}%`}></span></div>
              </div>
            {/each}
            <div class="part">
              <div class="row"><b>{t('ach.activist.discussions')}</b><span>{t('ach.activist.soon')}</span></div>
              <div class="bar"></div>
            </div>
          </div>
        {/if}
      {:else if a.level && !tiers}
        <!-- earned, one level: the day and how rare, one quiet line (the boxed card looked clunky) -->
        <!-- Fuel: no share of students (the server counts no givers) -->
        <p class="meta">{a.at ? dayMonth(a.at) : t('aw.have')}{#if a.code !== 'supporter'} · {t('person.rarity', { p: share(Math.max(a.levels[0].rarity, 0.001)) })}{/if}</p>
      {:else if next && !sponsor}
        <div class="prog">
          <div class="row"><b>{t('ach.progress', { count: a.count, need: next.need })}</b>{#if tiers}<span>{t('aw.toLevel', { tier: tierOf(a.levels.indexOf(next)) })}</span>{/if}</div>
          <div class="bar"><span style="width:{pct}%"></span></div>
        </div>
      {:else if !sponsor}
        <p class="top">{t('aw.topCount', { count: a.count })}</p>
      {/if}
      {#if tiers}
        <div class="steps" role="group">
          {#each a.levels as l, i (i)}
            <button class="step" class:fut={!l.reached} class:on={(peek || a.level) === i + 1} aria-label={tierOf(i)} onclick={() => look(i + 1)}>
              <MedalArt a={{ ...a, level: i + 1 }} size={32} /><span>{activist || sponsor ? tierOf(i) : l.need}</span>
            </button>
          {/each}
        </div>
        {#if !sponsor}<div class={['ladder', { levelsOnly: activist }]}>
          <div class="lh t-cap"><span>{t('aw.levels')}</span>{#if !activist}<span>{t('aw.need')}</span>{/if}<span>{t('aw.students')}</span></div>
          {#each ladder as l (l.i)}
            <div class="lv" class:got={l.reached}>
              <span class="ln">{#if l.reached}<Check size={15} strokeWidth={2.6} />{/if}{tierOf(l.i)}</span>
              {#if !activist}<span>{l.need}</span>{/if}<span>{share(l.rarity)}%</span>
            </div>
          {/each}
          {#if ladder.length < a.levels.length}<button class="lv more" onclick={() => { haptic.select(); all = true; }}>{t('aw.allLevels')}</button>{/if}
        </div>{/if}
      {:else if !a.level}
        <p class="t-foot rar">{t('person.rarity', { p: share(a.levels[0].rarity) })}</p>
      {/if}
    {/if}
  {:else if b}
    <p class="t-callout how">{t('aw.badgeHow')}</p>
  {:else if it.staff}
    <p class="t-callout how">{t(it.staff === 'admin' ? 'seal.adminHow' : 'seal.moderatorHow')}</p>
  {/if}

  <!-- small glass pills in the medal's metal, right under it, not a wide button at the bottom -->
  {#if ref || canShare || sunday}
    <div class="acts" style:--glow={glow || GLOW[0]}>
      {#if ref}<button class="pill glass glass-pill main" use:glass disabled={inviting} onclick={invite}><Megaphone size={17} />{t('ref.invite')}</button>{/if}
      {#if sunday}<button class="pill glass glass-pill main" use:glass disabled={finding} aria-busy={finding} onclick={here}><MapPin size={17} />{t(finding ? 'sun.finding' : 'sun.here')}</button>{/if}
      {#if canShare}<button class="pill glass glass-pill" class:main={!ref} use:glass disabled={sharing} onclick={shareIt}><Share size={17} />{t('aw.share')}</button>{/if}
    </div>
  {/if}
  </div>
</div>

<style>
  /* full screen: the profile dimmed and blurred, a faint wash of the medal's metal from above */
  .scrim { position: absolute; inset: 0; z-index: var(--z-sheet);
    background: radial-gradient(70% 45% at 50% 30%, rgba(var(--glow), 0.1), transparent 70%), rgba(3, 4, 10, 0.88); }
  /* Android + the WebGL medal (the capsule's title, the name under the medal and the x went missing
     for seconds): a full-screen blur re-rastered under a canvas that redraws every frame overran the GPU; solid there */
  .scrim.flat, :global(html.lowfx) .scrim { -webkit-backdrop-filter: none; backdrop-filter: none; background: radial-gradient(70% 45% at 50% 30%, rgba(var(--glow), 0.1), transparent 70%), rgba(3, 4, 10, 0.96); }
  .wrap { position: absolute; inset: 0; z-index: var(--z-sheet); pointer-events: none; display: flex; flex-direction: column; background: none; padding-bottom: var(--safe-bottom); }
  .wrap > :global(*) { pointer-events: auto; }
  /* the scroll ends above the home bar and fades out at its end */
  .page { flex: 1; min-height: 0; overflow-x: hidden; overflow-y: auto; scrollbar-width: none; padding: calc(max(var(--top), var(--head-bottom)) + 8px) 20px 20px; /* below the capsule even where Telegram reports no header */ display: flex; flex-direction: column;
    -webkit-mask-image: linear-gradient(black calc(100% - 20px), transparent); mask-image: linear-gradient(black calc(100% - 20px), transparent); }
  .page::-webkit-scrollbar, .steps::-webkit-scrollbar { display: none; }
  .page > :first-child { margin-top: auto; }
  .page > :last-child { margin-bottom: auto; }
  .acts { display: flex; justify-content: center; flex-wrap: wrap; gap: 10px; margin-top: 24px; }
  .pill { position: relative; height: 46px; padding: 0 22px; display: inline-flex; align-items: center; gap: 8px; border-radius: var(--r-full);
    color: var(--text); font: 650 var(--fs-body)/1 var(--font-text); background-color: rgba(255, 255, 255, 0.1); }
  .pill.main { background-color: rgba(var(--glow), 0.32); }
  .pill > :global(svg) { position: relative; }
  .pill:active { transform: scale(0.96); }
  .pill:disabled { opacity: 0.6; }
  .stage { position: relative; display: flex; justify-content: center; padding: 10px 0 6px; }
  .lit { padding: 56px 0 44px; --below: 44px; } /* --below: its padding under the coin; the coin's centre is 110 px (SIZE / 2) above that */
  .lit.hangs { padding-top: 140px; } /* the 3D medal's ribbon needs the room above, clear of the capsule */
  .spins { touch-action: pan-y; cursor: grab; user-select: none; -webkit-user-select: none; }
  /* behind the coin, still, like a medal in a display case: a very faint wash of its metal round it and a soft, low
     pool of light on the "shelf" under it (owner: wide rays read childish, a glow too loud). Both sit on the medal's
     centre, whatever room the ribbon takes */
  .halo, .rays { position: absolute; left: 50%; bottom: calc(var(--below) + 110px); border-radius: 50%; pointer-events: none; translate: -50% 50%; }
  .rays { width: 480px; aspect-ratio: 1; background: radial-gradient(closest-side, rgba(var(--glow), 0.07), rgba(var(--glow), 0.025) 55%, transparent); }
  .halo { bottom: calc(var(--below) - 36px); translate: -50% 0; width: 300px; height: 64px;
    background: radial-gradient(closest-side, rgba(var(--glow), 0.2), rgba(var(--glow), 0.06) 60%, transparent); }
  /* the halo, rays and shadow stay put: only the coin turns (the glow moving with the coin looked strange) */
  .shade { position: absolute; left: 50%; top: 50%; width: 196px; aspect-ratio: 1; border-radius: 50%; pointer-events: none; translate: -50% -50%;
    background: radial-gradient(closest-side, rgba(0, 0, 0, 0.55), rgba(0, 0, 0, 0.22) 62%, transparent);
    transform: translateY(18px); }
  .lit .shade { top: auto; bottom: calc(var(--below) + 110px); translate: -50% 50%; }
  .pop { position: relative; z-index: 1; display: inline-flex; perspective: 700px; }
  /* power saving stops the gyro (--gx would freeze off-centre): flat; reduced motion never starts it */
  :global(html.lowfx) .big { transform: none; }
  :global(html.lowfx) .edge { display: none; }
  @media (prefers-reduced-motion: reduce) { .sweep { animation: none; } .big { transform: none; } .edge { display: none; } }
  /* one narrow pass of light across the metal as it lands */
  .sweep { position: absolute; inset: 0; border-radius: 50%; pointer-events: none; mix-blend-mode: overlay; background-size: 300% 100%;
    background-image: linear-gradient(115deg, transparent 46%, rgba(255, 255, 255, 0.55) 50%, transparent 54%); background-position: 130% 0;
    animation: sweep 1.4s 0.55s cubic-bezier(0.4, 0, 0.2, 1) both; }
  @keyframes sweep { to { background-position: -30% 0; } }
  /* under the coin, Apple's award view: the name large, one quiet line, the words, a quiet meta line */
  .kick { text-align: center; margin-top: 6px; font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text-2); }
  .meta { text-align: center; margin-top: 14px; font: 560 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  /* the coin only turns, it never slides. No transition: glass.ts's lerp already smooths --gx/--gy */
  .big { position: relative; display: inline-flex; will-change: transform; transform-style: preserve-3d;
    transform: rotateX(calc(var(--gy, 0) * -22deg)) rotateY(calc(var(--gx, 0) * 26deg + var(--spin, 0deg))); }
  .big.flat { transform: none; }
  .hid { visibility: hidden; }
  .halo, .rays, .shade { transition: opacity 0.9s cubic-bezier(0.2, 0.8, 0.2, 1); }
  .dim :is(.halo, .rays, .shade) { opacity: 0; }
  .gl { position: absolute; inset: 0; pointer-events: none; }
  /* the face hides when it turns away; a drawn medal's back is ui/coinback's reverse; the others' the same disc, mirrored, darker and flatter */
  .face { position: relative; display: inline-flex; }
  .coin .face { -webkit-backface-visibility: hidden; backface-visibility: hidden; isolation: isolate; }
  .back { position: absolute; inset: 0; display: inline-flex; -webkit-backface-visibility: hidden; backface-visibility: hidden;
    transform: translateZ(calc(var(--th) * -1)) rotateY(180deg) scaleX(-1); }
  .coin .back:not(.struck) > :global(:first-child) { filter: grayscale(0.55) brightness(0.62) contrast(1.15); }
  .back canvas { position: absolute; inset: 0; width: 100%; height: 100%; transform: scaleX(-1); } /* .back mirrors: the relief's light stays on its upper left */
  .back::after { content: ''; position: absolute; inset: 0; border-radius: 50%; box-shadow: inset 0 2px 3px rgba(0, 0, 0, 0.5), inset 0 -1px 2px rgba(255, 255, 255, 0.18); }
  /* the edge: a facet stands on the circle, square to the face (its width runs into the depth, its height along the
     rim). Soft milling across it, six ridges a facet so they tile round the coin; its edges catch a little light; a
     facet turned away is never drawn */
  .edge { position: absolute; left: 50%; top: 50%; width: var(--th); height: var(--fl); margin: calc(var(--fl) / -2) 0 0 calc(var(--th) / -2);
    pointer-events: none; -webkit-backface-visibility: hidden; backface-visibility: hidden;
    transform: translateZ(calc(var(--th) / -2)) rotate(var(--a)) translateX(var(--ap)) rotateY(90deg);
    background: linear-gradient(0deg, rgba(0, 0, 0, 0.2) 0 50%, rgba(255, 255, 255, 0.1) 50%) 0 0 / 100% calc(100% / 6),
      linear-gradient(90deg, rgba(255, 255, 255, 0.28), transparent 12% 88%, rgba(255, 255, 255, 0.28)), rgb(var(--edge)); }
  /* its shade: the light from above, baked in; where trig in calc() runs (iOS 15.4+, Chrome 111+), also how squarely
     it faces me as the coin turns: darker as it slides to the glance, brightest head on */
  .edge::after { content: ''; position: absolute; inset: 0; background: rgb(0, 0, 0); opacity: calc(var(--d) + 0.12); }
  @supports (opacity: calc(sin(1deg))) {
    .edge::after { opacity: calc(var(--d) + 0.4 * (1 - max(0, -1 * var(--c) * sin(var(--gx, 0) * 26deg + var(--spin, 0deg))))); }
  }
  /* the coin's body: a solid disc of the edge's metal under the art, front and back, out to the facets' circle. A seal
     paints its disc smaller (106.5 of 110 px): without it the gap to the edge showed through when tilted (Codex review) */
  .coin :is(.face, .back)::before { content: ''; position: absolute; inset: 0; z-index: -1; border-radius: 50%;
    background: linear-gradient(rgba(0, 0, 0, 0.42), rgba(0, 0, 0, 0.42)), rgb(var(--edge)); }
  .coin .face > :global(:first-child), .coin :is(.face, .back) :global(img) { box-shadow: none; filter: none; }
  /* a soft specular band that slides with the tilt, as on polished metal (round medals only: a pin's corners stay clean) */
  .shine { display: none; }
  .round .shine { display: block; position: absolute; inset: 0; border-radius: 50%; pointer-events: none; mix-blend-mode: soft-light;
    background: linear-gradient(125deg, transparent calc(28% + var(--gx, 0) * 34% + var(--gy, 0) * 14%), rgba(255, 255, 255, 0.5) calc(40% + var(--gx, 0) * 34% + var(--gy, 0) * 14%), transparent calc(54% + var(--gx, 0) * 34% + var(--gy, 0) * 14%)); }
  .name { text-align: center; margin-top: 10px; color: var(--text); font: 750 var(--fs-title)/1.12 var(--font-display); letter-spacing: -0.02em; }
  .got { text-align: center; margin-top: 2px; }
  .tier { text-align: center; margin-top: 4px; font: 650 14px/1.3 var(--font-text); color: var(--accent-text); }
  .how { text-align: center; margin: 14px 12px 0; color: var(--text-2); }

  .vars { display: flex; justify-content: center; gap: 8px; margin-top: 16px; }
  .var { flex: 0 1 104px; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 10px 4px 8px; border-radius: var(--r-m);
    font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); transition: background-color .2s; }
  .var img { width: 56px; height: 56px; object-fit: contain; filter: grayscale(1) brightness(0.7); opacity: 0.4; transition: filter .2s, opacity .2s; }
  .var span { max-width: 100%; text-align: center; }
  .var.have img { filter: grayscale(0.6) brightness(0.85); opacity: 0.7; }
  .var.mine img { filter: drop-shadow(0 4px 10px rgba(0, 0, 0, 0.5)); opacity: 1; }
  .var.mine { color: var(--text); }
  .var.on { background: rgba(255, 255, 255, 0.08); }
  .var:active { transform: scale(0.96); }
  .prog { margin-top: 16px; padding: 12px 14px; border-radius: var(--r-m); background: var(--surface-2); }
  .multi { display: grid; gap: var(--s-3); }
  .prog .row { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
  .prog b { font: 720 17px/1.2 var(--font-display); }
  .prog .row span { font: 560 13px/1.2 var(--font-text); color: var(--text-2); }
  .bar { height: 8px; margin-top: 10px; border-radius: 4px; background: var(--surface-3); overflow: hidden; }
  .bar span { display: block; height: 100%; border-radius: 4px; background: var(--text); }
  .rar { text-align: center; margin-top: 8px; }
  .top { text-align: center; margin-top: 14px; font: 650 14px/1.3 var(--font-text); color: var(--success-text); }

  /* every level in a row: mine and below lit, the rest dim with what they take; the one shown in the hero raised */
  .steps { flex: none; display: flex; gap: 2px; margin: 14px -20px 0; padding: 4px 20px; overflow-x: auto; scrollbar-width: none; justify-content: safe center; }
  .step { flex: 1 1 0; min-width: 34px; max-width: 52px; display: flex; flex-direction: column; align-items: center; gap: 5px; padding: 6px 0 4px; border-radius: var(--r-m);
    font: 600 var(--fs-cap)/1 var(--font-text); color: var(--text-3); transition: background-color 0.2s, color 0.2s; }
  .step > :global(.medal) { transition: transform 0.25s cubic-bezier(.2,.9,.25,1), opacity 0.2s, filter 0.2s; }
  .step.fut > :global(.medal) { opacity: 0.4; filter: grayscale(0.7); }
  .step.on { color: var(--text); background: rgba(255, 255, 255, 0.08); }
  .step.on > :global(.medal) { opacity: 1; filter: none; transform: scale(1.08); }
  .step:active > :global(.medal) { transform: scale(0.94); }
  .ladder { margin-top: 14px; display: flex; flex-direction: column; border-radius: var(--r-m); background: var(--surface-2); padding: 4px 0; }
  .lh, .lv { display: grid; grid-template-columns: 1fr 70px 90px; align-items: center; padding: 8px 14px; }
  .levelsOnly :is(.lh, .lv) { grid-template-columns: 1fr auto; }
  .lh { color: var(--text-3); padding-bottom: 4px; }
  .lh span:not(:first-child), .lv span:not(:first-child) { text-align: right; }
  .lv { font: 600 14.5px/1.2 var(--font-text); color: var(--text-2); }
  .lv + .lv { box-shadow: inset 0 1px 0 var(--line); }
  .lv.got { color: var(--text); }
  .ln { display: inline-flex; align-items: center; gap: 6px; }
  .lv.got .ln { color: var(--success-text); }
  .more { display: block; width: 100%; text-align: center; color: var(--accent-text); font-weight: 600; }
</style>
