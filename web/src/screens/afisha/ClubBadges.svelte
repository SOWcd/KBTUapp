<script lang="ts">
  // My clubs on top of the Clubs tab: each is its badge on its own lanyard, hanging from above the screen, in a row that
  // is swiped. The one I'm president of is first and large (lib/badgeOrder.ts), the others smaller beside it. On a badge:
  // the club, my role, and the one thing that matters now: new applications for who takes them, else what's next there;
  // nothing to say, no line (its room is kept, so nothing moves when it lands). A tap: the badge grows into the club's
  // Studio (ui/Pane grows) and Back folds it into the same badge; a held press offers Leave.
  // The material is the profile badge's, standing still: no hologram, no tilt, its art mounted as it nears the view.
  import { untrack } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import type { EventCard, Membership } from '../../lib/api';
  import { api } from '../../lib/api';
  import { STRAP, clubLook, lookVars, skinOf } from '../../lib/awards';
  import { badgeOrder, used } from '../../lib/badgeOrder';
  import { nextLines } from '../../lib/clubs';
  import { coverOf } from '../../lib/covers';
  import { cwn } from '../../lib/i18n/club';
  import { t } from '../../lib/i18n/index.svelte';
  import { canLeave, may, roleLabel } from '../../lib/perms';
  import { nameOf } from '../../lib/short';
  import { data } from '../../lib/state/data.svelte';
  import { leaveClub } from '../../lib/state/going';
  import { riseFrom, sheets } from '../../lib/state/sheets';
  import { overlays, ui } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import LanyardBand from '../../ui/LanyardBand.svelte';
  import { longPress } from '../../ui/longpress';
  import { menu } from '../../ui/menu';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import OrgMedal from '../../ui/OrgMedal.svelte';
  import '../../ui/lanyard.css';

  // soon: each club's next event (the tab's own clock)
  let { memberships, soon }: { memberships: Membership[]; soon: Map<number, EventCard> } = $props();
  const next = $derived(nextLines(soon));

  // the order changes only while the tab is away, so Back finds the badge where it was tapped
  let last = $state(used()), shelf = $state<HTMLElement>();
  $effect(() => { if (ui.tab !== 'club') untrack(() => { last = used(); if (shelf) shelf.scrollLeft = 0; }); });
  const mine = $derived(badgeOrder(memberships, last));

  // new applications, the Studio's own count (its "Recruiting" row): asked when the tab is looked at and when Studio closes
  let apps = $state<Record<number, number>>({});
  const inside = $derived(overlays.some((o) => o.stat === 'sheet.studio' && !o.closing));
  $effect(() => {
    if (ui.tab !== 'club' || inside) return;
    void data.rev;
    for (const m of memberships) {
      const id = m.org.id, team = may(m, 'team'), rounds = may(m, 'casting');
      if (team || rounds) Promise.all([team ? api.joinRequests(id) : [], rounds ? api.round(id) : null])
        .then(([asked, round]) => { apps[id] = asked.length + (round?.counts?.new ?? 0); }, () => { /* the last count stays */ });
    }
  });

  const open = (m: Membership, card: Element | null) => { haptic.tap(); riseFrom(card); void sheets.studio(m.org.id); };
  const hold = (m: Membership) => (el: HTMLElement) => menu(el, [{ label: t('clubs.open'), onselect: () => open(m, el) }, { label: t('clubs.leave'), destructive: true, onselect: () => void leaveClub(m) }]);

  // the art is layered pictures: a badge mounts its own only as it nears the row's view, then keeps it
  const near = new SvelteSet<number>();
  const nearing = (id: number) => (el: HTMLElement) => {
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { near.add(id); io.disconnect(); } }, { root: el.parentElement, rootMargin: '0px 60%' });
    io.observe(el);
    return () => io.disconnect();
  };
</script>

<div class={['shelf', 'hscroll', { one: mine.length === 1 }]} role="group" aria-label={t('clubs.mineTitle')} bind:this={shelf}>
  {#each mine as m, i (m.org.id)}
    {@const look = skinOf(m.org)}
    {@const club = !!look && !!clubLook(look)}
    {@const vars = look && club ? lookVars(look) : ''}
    {@const n = apps[m.org.id] ?? 0}
    {@const line = n ? cwn('cla.apps', n) : next.get(m.org.id)}
    <div class={['peg', look, { club, main: i === 0 }]} style={vars} {@attach nearing(m.org.id)}>
      <div class={['strap', 'lan-strap', { plain: !look }]} aria-hidden="true">{#if look}<span>{STRAP[look]}</span>{/if}</div>
      <button class={['badge', 'rest', { club, main: i === 0 }]} style="{vars}{look ? '' : `;background:${coverOf(m.org)}`}" aria-label={[nameOf(m.org), roleLabel(m), line].filter(Boolean).join(', ')}
        onclick={(ev) => open(m, ev.currentTarget)} {@attach canLeave(m) && longPress(hold(m))}>
        {#if look}{#if near.has(m.org.id)}<LanyardBand {look} wide qr />{/if}{:else}<i class="lit"></i>{/if}
        <span class="id"><b>{nameOf(m.org)}</b><i class="role">{roleLabel(m)}</i></span>
        <span class="medal">{#if look}<OrgMedal {look} logo={m.org.logo ?? null} />{:else}<span class="rim"><OrgLogo org={m.org} size={42} /></span>{/if}</span>
        {#if line}<span class={['now', { ask: n }]}><span class="ellipsis">{line}</span></span>{/if}
      </button>
      <i class="lan-clip" aria-hidden="true"></i>
    </div>
  {/each}
</div>

<style>
  /* the straps come from above the screen: the row starts at its top edge and the page's own gap is inside it, as is the
     room its badges' shadow falls in (cut at the row's edge, it left a line across the light page) */
  .shelf { --drop: calc(var(--page-top) + 34px); align-items: stretch; gap: var(--s-3); margin: calc(-1 * var(--page-top)) calc(-1 * var(--gutter)) calc(-1 * var(--s-8));
    padding: var(--drop) var(--gutter) calc(var(--s-6) + var(--s-8)); scroll-padding-inline: var(--gutter); }
  @media (min-width: 800px) { .shelf { --go: linear-gradient(90deg, transparent, black var(--gutter) calc(100% - var(--gutter)), transparent); -webkit-mask-image: var(--go); mask-image: var(--go); } }
  .peg { position: relative; flex: none; display: flex; width: 62%; max-width: 300px; scroll-snap-align: start; }
  .peg.main { width: 84%; max-width: 420px; }
  .one .peg.main { width: 100%; max-width: none; }
  .strap { position: absolute; top: calc(-1 * var(--drop)); left: 50%; width: 26px; height: var(--drop); margin-left: -13px; display: flex; justify-content: center; align-items: flex-end; padding-bottom: 7px; overflow: hidden; }
  .strap.plain { background: linear-gradient(90deg, rgb(24, 24, 26), rgb(74, 74, 79) 50%, rgb(24, 24, 26)); }

  .badge { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: space-between; gap: var(--s-3); min-height: 188px; padding: 22px 14px 14px; overflow: hidden; border-radius: var(--r-l);
    text-align: left; color: var(--on-accent); box-shadow: inset 0 1px 0 var(--media-line), var(--media-lift); transition: transform var(--t-spring) var(--ease-bounce); -webkit-tap-highlight-color: transparent; }
  .badge.club { background: linear-gradient(155deg, var(--c1), var(--c2) 55%, var(--c3)); color: var(--ink); }
  .badge:active { transform: scale(0.98); opacity: 1; transition-duration: var(--t-press); }
  .badge :global(.band *) { animation-play-state: paused !important; }
  /* no lanyard yet: its logo's colours under a white gleam, a soft shade behind the words */
  .lit { position: absolute; inset: 0; background: radial-gradient(80% 110% at 100% 0%, var(--media-chip), transparent 62%), var(--media-shade); }
  .medal { position: absolute; top: 18px; right: 14px; width: 48px; height: 48px; }
  .main .medal { width: 56px; height: 56px; }
  .rim { display: grid; place-items: center; width: 100%; height: 100%; border-radius: var(--r-m); background: white; }

  .id { position: relative; display: flex; flex-direction: column; align-items: flex-start; padding-right: 54px; }
  .main .id { padding-right: 30%; }
  .id b { max-width: 100%; font: 700 var(--fs-card)/1.15 var(--font-display); letter-spacing: -0.02em; overflow-wrap: break-word; text-shadow: var(--tsh, var(--media-text-shadow));
    display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .main .id b { font-size: var(--fs-sec); }
  .role { margin-top: 6px; font: 600 var(--fs-cap)/1.3 var(--font-text); font-style: normal; color: var(--role, inherit); text-shadow: var(--tsh, var(--media-text-shadow)); }
  .main .role { font-size: var(--fs-sub); }

  /* the one thing: what's next as a line on the art; applications to answer on white, the only thing here that asks */
  .now { position: relative; align-self: flex-start; max-width: 100%; display: flex; padding: 6px var(--s-3); border-radius: var(--r-full); background: var(--media-pill); color: white;
    font: 600 var(--fs-sub)/1.3 var(--font-text); font-variant-numeric: tabular-nums; animation: come var(--t-base) var(--ease) backwards; }
  .now.ask { background: white; color: black; }
  .now > span { min-width: 0; }
  :global(.pane) > .badge .now { animation: none; } /* the copy that grows into Studio has its line from the first frame */
  @keyframes come { from { opacity: 0; } }
</style>
