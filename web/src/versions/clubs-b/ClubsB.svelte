<script lang="ts">
  // Clubs B: "The Constellation" — a dense, spatial grid of club marks on a black field.
  // My clubs as prominent tiles at top, the rest as a searchable mosaic below. No cards, no
  // categories upfront — just marks, names, and the people you know inside. Recruiting clubs
  // pulse; friends inside show as stacked micro-avatars. A single inline search narrows everything.
  import type { Membership, Org } from '../../lib/api';
  import { byWeight, hit, soonByOrg, soonWhen, nextLines, roundDue } from '../../lib/clubs';
  import { nameOf, shortOf } from '../../lib/short';
  import { chatsFor, data, loadChats } from '../../lib/state/data.svelte';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { ui } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import { nowTs } from '../../lib/time';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import Avatar from '../../ds/Avatar.svelte';
  import Icon from '../../ds/Icon.svelte';
  import Badge from '../../ds/Badge.svelte';

  $effect(() => { if ((session.me?.id ?? null) !== chatsFor) loadChats(); });

  const SCHOOLISH = new Set(['school', 'office']);
  const clubs = $derived(data.orgs.filter((o) => !SCHOOLISH.has(o.kind)));
  const schools = $derived(data.orgs.filter((o) => SCHOOLISH.has(o.kind)));
  const memberOf = $derived(new Set((session.me?.memberships ?? []).map((m) => m.org.id)));
  const mine = $derived((session.me?.memberships ?? []).filter((m) => !SCHOOLISH.has(m.org.kind)).sort((a, b) => byWeight(
    data.orgs.find((o) => o.id === a.org.id) ?? a.org as unknown as Org,
    data.orgs.find((o) => o.id === b.org.id) ?? b.org as unknown as Org
  )));
  let now = $state(nowTs());
  const candidates = $derived([...data.events, ...Object.values(data.studio).flat()]);
  const soon = $derived(soonByOrg(candidates, now));
  const next = $derived(nextLines(soon));

  // Refresh clock when tab is active
  $effect.pre(() => {
    if (ui.tab !== 'club') return;
    now = nowTs();
    const first = candidates.filter((e) => e.startsAt > now).sort((a, b) => a.startsAt - b.startsAt)[0];
    if (!first) return;
    const ms = Math.max(1000, (first.startsAt - now) * 1000);
    const id = setTimeout(() => (now = nowTs()), ms);
    return () => clearTimeout(id);
  });

  // Search
  let q = $state('');
  const query = $derived(q.trim().toLowerCase());
  const searching = $derived(!!query);

  // Filter: All | Recruiting | Following
  type Filter = 'all' | 'recruiting' | 'following';
  let filter = $state<Filter>('all');

  const outside = (o: Org) => !memberOf.has(o.id);
  const recruiting = $derived(clubs.filter((o) => outside(o) && (o.round || o.recruiting)).sort((a, b) => {
    if (a.round && !b.round) return -1;
    if (!a.round && b.round) return 1;
    if (a.round && b.round) return a.round.closesAt - b.round.closesAt;
    return byWeight(a, b);
  }));
  const followed = $derived(clubs.filter((o) => o.subscribed && !memberOf.has(o.id)).sort(byWeight));

  // The displayed list depends on search and filter
  const displayed = $derived.by((): Org[] => {
    if (searching) return [...data.orgs, ...data.small].filter((o) => hit(o, q)).sort(byWeight);
    if (filter === 'recruiting') return recruiting;
    if (filter === 'following') return followed;
    return [...clubs.filter((o) => !o.quiet).sort((a, b) => b.rank - a.rank), ...schools, ...clubs.filter((o) => o.quiet).sort(byWeight)];
  });

  // Subtitle for a club row
  function sub(o: Org): string {
    if (searching && outside(o) && (o.round || o.recruiting)) {
      return o.round ? roundDue(o.round.closesAt) : t('clubs.openNow');
    }
    const n = next.get(o.id);
    if (n) return n.split(' · ').pop() ?? '';
    if (o.friendsN) return t('clubs.friendsShort', { n: o.friendsN });
    return '';
  }

  const open = (id: number) => sheets.club(id);
  const openMine = (m: Membership) => { haptic.tap(); sheets.studio(m.org.id); };
  const isDoor = (o: Org) => outside(o) && (o.round || o.recruiting);
  const logoSrc = (o: Org) => o.logo ?? undefined;
  const loaded = $derived(data.orgs.length > 0 || data.eventsReady);
</script>

<div class="ds clubs-b">
  <!-- Large title bar -->
  <header class="topbar">
    <h1 class="title">{t('clubs.clubs')}</h1>
  </header>

  <div class="scroll">
    <!-- Inline search -->
    <div class="bar">
      <div class="search-field" class:active={searching}>
        <Icon name="search" size="m" />
        <input
          type="search"
          enterkeyhint="search"
          placeholder={t('clubs.search')}
          bind:value={q}
          autocomplete="off"
        />
        {#if searching}
          <button class="clear" onclick={() => (q = '')} aria-label="Clear">
            <Icon name="x" size="s" />
          </button>
        {/if}
      </div>
    </div>

    {#if !loaded}
      <!-- Loading skeleton -->
      <div class="skel" aria-busy="true" aria-hidden="true">
        <span class="skel-bar" style:width="40%"></span>
        <div class="skel-grid">
          {#each Array(6) as _}<span class="skel-circle"></span>{/each}
        </div>
        <span class="skel-bar" style:width="30%"></span>
        <div class="skel-rows">
          {#each Array(6) as _}
            <div class="skel-row"><span class="skel-circle sm"></span><div class="skel-lines"><span class="skel-bar"></span><span class="skel-bar" style:width="45%"></span></div></div>
          {/each}
        </div>
      </div>
    {:else if !searching}
      <!-- Filter chips -->
      {#if recruiting.length || followed.length}
        <div class="chips" role="radiogroup" aria-label="Filter">
          <button class="chip" class:on={filter === 'all'} aria-pressed={filter === 'all'} onclick={() => (filter = 'all')}>
            {t('clubs.allClubs')}<span class="chip-n">{clubs.length}</span>
          </button>
          {#if recruiting.length}
            <button class="chip" class:on={filter === 'recruiting'} aria-pressed={filter === 'recruiting'} onclick={() => (filter = 'recruiting')}>
              {t('clubs.recruitingNow')}<span class="chip-n">{recruiting.length}</span>
            </button>
          {/if}
          {#if followed.length}
            <button class="chip" class:on={filter === 'following'} aria-pressed={filter === 'following'} onclick={() => (filter = 'following')}>
              {t('clubs.following')}<span class="chip-n">{followed.length}</span>
            </button>
          {/if}
        </div>
      {/if}

      <!-- My clubs: horizontal avatar rail -->
      {#if mine.length && filter === 'all'}
        <section class="my-clubs" aria-label={t('clubs.mineTitle')}>
          <h2 class="sec-title">{t('clubs.mineTitle')}</h2>
          <div class="mine-rail">
            {#each mine as m (m.org.id)}
              {@const ev = soon.get(m.org.id)}
              <button class="mine-tile" onclick={() => openMine(m)}>
                <span class="mine-av">
                  <Avatar name={m.org.name} src={logoSrc(m.org as unknown as Org)} size="l" />
                  {#if ev}<span class="ev-dot" aria-hidden="true"></span>{/if}
                </span>
                <span class="mine-name">{shortOf(m.org)}</span>
                {#if ev}<span class="mine-next">{soonWhen(ev)}</span>{/if}
              </button>
            {/each}
          </div>
        </section>
      {/if}
    {/if}

    <!-- Main list -->
    {#if loaded}
      {#if displayed.length}
        <section class="directory" aria-label={t('clubs.allClubs')}>
          {#if !searching && filter === 'all'}<h2 class="sec-title">{t('clubs.explore')}</h2>{/if}
          <div class="org-list">
            {#each displayed as o (o.id)}
              {@const door = isDoor(o)}
              {@const isMine = memberOf.has(o.id)}
              {@const friendFaces = o.friends?.slice(0, 3) ?? []}
              <button class="org-row" class:quiet={o.quiet} onclick={() => open(o.id)}>
                <span class="org-av" class:pulse={door}>
                  <Avatar name={o.name} src={logoSrc(o)} size="m" />
                </span>
                <span class="org-info">
                  <span class="org-name">
                    {nameOf(o)}
                    {#if o.official && o.kind === 'club'}<span class="off-mark" aria-label="Official">&#10003;</span>{/if}
                  </span>
                  <span class="org-meta">
                    {#if friendFaces.length}
                      <span class="friend-stack">
                        {#each friendFaces as p (p.id)}<Avatar name={p.name} src={p.avatar ?? undefined} size="xs" />{/each}
                      </span>
                    {/if}
                    <span class="meta-text">{sub(o) || tn('club.members', o.members)}</span>
                  </span>
                </span>
                {#if door && !isMine}
                  <span class="door-badge">
                    <Badge variant="neutral" label={o.round ? t('clubs.apply') : t('clubs.open')} />
                  </span>
                {:else if isMine}
                  <span class="check-mark"><Icon name="check" size="s" /></span>
                {/if}
              </button>
            {/each}
          </div>
        </section>
      {:else if searching}
        <p class="empty-line">{t('clubs.nothing')}</p>
      {:else if filter === 'recruiting'}
        <p class="empty-line">{t('clubs.noRecruiting')}</p>
      {:else if filter === 'following'}
        <p class="empty-line">{t('clubs.noFollowing')}</p>
      {/if}

      <!-- New club -->
      {#if !searching && filter === 'all'}
        <section class="footer-actions">
          <button class="new-club" onclick={() => asStudent(() => sheets.createClub(), 'newclub')}>
            <span class="plus-circle"><Icon name="plus" size="l" /></span>
            <span class="new-label">{t('create.button')}</span>
          </button>
        </section>
      {/if}
    {/if}

    <div class="clearance"></div>
  </div>
</div>

<style>
  /* Root */
  .clubs-b {
    position: absolute; inset: 0; display: flex; flex-direction: column;
    background: var(--color-bg); color: var(--color-text-1);
  }

  /* Title bar */
  .topbar {
    flex: none; display: flex; align-items: flex-end; justify-content: space-between;
    padding: var(--safe-top) var(--gutter) 0;
    min-height: calc(var(--safe-top) + var(--topbar-h));
  }
  .title {
    font: var(--type-title-1); letter-spacing: var(--tracking-title);
    margin: 0; padding: var(--space-2) 0;
  }

  .scroll {
    flex: 1; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain;
    padding: 0 var(--gutter);
  }

  /* Search bar */
  .bar { padding: var(--space-2) 0 var(--space-3); position: sticky; top: 0; z-index: 2; background: var(--color-bg); }
  .search-field {
    display: flex; align-items: center; gap: var(--space-2); height: var(--control-m);
    padding: 0 var(--space-4); border-radius: var(--radius-full);
    background: var(--color-fill-1); color: var(--color-text-3);
    transition: background var(--dur-fast) var(--ease-standard);
  }
  .search-field.active { background: var(--color-fill-2); color: var(--color-text-1); }
  .search-field input {
    flex: 1; border: 0; background: transparent; color: var(--color-text-1); caret-color: var(--color-accent);
    font: var(--type-body); outline: none; min-width: 0;
  }
  .search-field input::placeholder { color: var(--color-text-3); }
  .search-field input::-webkit-search-cancel-button { display: none; }
  .clear {
    display: grid; place-items: center; width: var(--control-s); height: var(--control-s);
    border-radius: var(--radius-full); background: var(--color-fill-2); color: var(--color-text-2);
    border: 0; cursor: pointer; flex: none;
  }

  /* Section titles */
  .sec-title {
    margin: 0 0 var(--space-3); font: var(--type-title-2); letter-spacing: var(--tracking-title);
    color: var(--color-text-1);
  }

  /* Filter chips (inline, not a component) */
  .chips {
    display: flex; gap: var(--space-2); overflow-x: auto; scrollbar-width: none;
    padding-bottom: var(--space-4);
    margin: 0 calc(var(--gutter) * -1); padding-left: var(--gutter); padding-right: var(--gutter);
  }
  .chips::-webkit-scrollbar { display: none; }
  .chip {
    position: relative; display: inline-flex; align-items: center; gap: var(--space-1);
    height: var(--chip-h); padding: 0 var(--space-4); flex: none;
    border-radius: var(--radius-full); border: 0;
    background: var(--color-fill-1); color: var(--color-text-2);
    font: var(--type-caption-strong); white-space: nowrap; cursor: pointer;
    -webkit-tap-highlight-color: transparent;
    transition: background var(--dur-fast) var(--ease-standard), color var(--dur-fast) var(--ease-standard), transform var(--dur-instant) var(--ease-standard);
  }
  .chip::before { content: ''; position: absolute; inset: -4px 0; } /* 36 seen, 44 to the finger */
  .chip:active { transform: scale(var(--press-scale)); }
  .chip.on { background: var(--color-accent); color: var(--color-on-accent); }
  .chip-n { font: var(--type-micro); opacity: 0.6; }

  /* My clubs rail */
  .my-clubs { padding-bottom: var(--space-6); }
  .mine-rail {
    display: flex; gap: var(--space-4); overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity;
    margin: 0 calc(var(--gutter) * -1); padding: 0 var(--gutter);
  }
  .mine-rail::-webkit-scrollbar { display: none; }
  .mine-tile {
    flex: none; display: flex; flex-direction: column; align-items: center; gap: var(--space-1);
    width: calc(var(--space-16) + var(--space-4)); scroll-snap-align: start;
    border: 0; background: transparent; color: var(--color-text-1); cursor: pointer; padding: 0;
    -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .mine-tile:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .mine-av { position: relative; }
  .ev-dot {
    position: absolute; right: 0; bottom: 0; width: var(--space-2); height: var(--space-2);
    border-radius: var(--radius-full); background: var(--color-accent);
    outline: calc(var(--hairline) * 2) solid var(--color-bg);
  }
  .mine-name {
    font: var(--type-caption); text-align: center; max-width: 100%;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .mine-next {
    font: var(--type-micro); color: var(--color-text-2); font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  /* Directory list */
  .directory { padding-bottom: var(--space-4); }
  .org-list {
    display: flex; flex-direction: column;
    background: var(--color-surface-1); border-radius: var(--radius-md); overflow: hidden;
  }

  .org-row {
    position: relative; display: flex; align-items: center; gap: var(--space-3);
    padding: var(--space-2) var(--space-4); min-height: var(--space-16);
    border: 0; background: transparent; color: var(--color-text-1); text-align: start;
    cursor: pointer; -webkit-tap-highlight-color: transparent; width: 100%;
    transition: background-color var(--dur-instant) var(--ease-standard);
  }
  .org-row:active { background: var(--color-fill-1); }
  .org-row:focus-visible { box-shadow: var(--focus-ring); outline: none; }
  .org-row + .org-row::before {
    content: ''; position: absolute; top: 0;
    left: calc(var(--space-4) + var(--avatar-m) + var(--space-3));
    right: 0; border-top: var(--hairline) solid var(--color-separator);
  }
  .org-row.quiet { opacity: 0.5; }

  .org-av { position: relative; flex: none; }
  .org-av.pulse::after {
    content: ''; position: absolute; inset: calc(-1 * var(--space-1)); border-radius: var(--radius-full);
    border: calc(var(--hairline) * 2) solid var(--color-accent);
    animation: ring-pulse 2.4s var(--ease-standard) infinite;
  }
  @keyframes ring-pulse { 0%, 100% { opacity: 0.4; transform: scale(1); } 50% { opacity: 1; transform: scale(1.06); } }
  @media (prefers-reduced-motion: reduce) { .org-av.pulse::after { animation: none; opacity: 0.6; } }

  .org-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--space-0-5); }
  .org-name {
    display: flex; align-items: center; gap: var(--space-1);
    font: var(--type-body); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .off-mark { color: var(--color-text-2); font-size: 0.75em; }
  .org-meta {
    display: flex; align-items: center; gap: var(--space-1);
    font: var(--type-callout); color: var(--color-text-2);
  }
  .meta-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }

  .friend-stack { display: flex; flex: none; }
  .friend-stack > :global(* + *) { margin-left: calc(-1 * var(--space-1)); }

  .door-badge { flex: none; }
  .check-mark { flex: none; color: var(--color-text-3); }

  /* Empty state */
  .empty-line {
    padding: var(--space-10) var(--space-4); text-align: center;
    font: var(--type-body); color: var(--color-text-3);
  }

  /* New club button */
  .footer-actions { padding: var(--space-4) 0 var(--space-2); }
  .new-club {
    display: flex; align-items: center; gap: var(--space-3); width: 100%;
    padding: var(--space-3) var(--space-4); border: 0; border-radius: var(--radius-md);
    background: var(--color-surface-1); color: var(--color-text-2); cursor: pointer;
    -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .new-club:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .new-club:focus-visible { box-shadow: var(--focus-ring); outline: none; }
  .plus-circle {
    display: grid; place-items: center; width: var(--avatar-m); height: var(--avatar-m);
    border-radius: var(--radius-full); background: var(--color-fill-2);
  }
  .new-label { font: var(--type-body); }

  /* Skeleton loading */
  .skel { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4) 0; }
  .skel-grid { display: flex; gap: var(--space-3); flex-wrap: wrap; }
  .skel-circle { flex: none; width: var(--avatar-l); height: var(--avatar-l); border-radius: var(--radius-full); }
  .skel-circle.sm { width: var(--avatar-m); height: var(--avatar-m); }
  .skel-rows { display: flex; flex-direction: column; gap: var(--space-3); }
  .skel-row { display: flex; align-items: center; gap: var(--space-3); }
  .skel-lines { flex: 1; display: flex; flex-direction: column; gap: var(--space-1); }
  .skel-bar { display: block; height: 12px; border-radius: var(--radius-full); width: 70%; }
  .skel-circle, .skel-bar {
    background: var(--color-fill-1); animation: breathe 1.4s ease-in-out infinite alternate;
  }
  @keyframes breathe { from { opacity: 1; } to { opacity: 0.45; } }
  @media (prefers-reduced-motion: reduce) { .skel-circle, .skel-bar { animation: none; } }

  .clearance { height: var(--island-clearance); }
</style>
