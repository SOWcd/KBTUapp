<script lang="ts">
  // Afisha B: a vertical-timeline Afisha where the day is a scroll, not a grid.
  // One immersive hero at the top, then a tight timeline of event rows that students scan fast.
  // Extra ideas: "Your day" summary strip with countdown, friend faces per event, inline quick-go.
  import { data, prefetchEvent, toggleGoing, goingBusy, goingPending, warm } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { goTab } from '../../lib/state/ui.svelte';
  import { touchAhead } from '../../lib/touch';
  import { isLive, endOf } from '../../lib/eventTime';
  import { coverFor } from '../../lib/photo';
  import { nowTs, dayNo, time, relDay, soon } from '../../lib/time';
  import { t } from '../../lib/i18n/index.svelte';
  import { afishaFilter, filterEvents, active } from '../../lib/state/afisha.svelte';
  import type { EventCard, PersonRef } from '../../lib/api';

  import TopBar from '../../ds/TopBar.svelte';
  import Avatar from '../../ds/Avatar.svelte';
  import Badge from '../../ds/Badge.svelte';
  import Button from '../../ds/Button.svelte';
  import Cover from '../../ds/Cover.svelte';
  import Emoji from '../../ui/Emoji.svelte';
  import EmptyState from '../../ds/EmptyState.svelte';
  import Icon from '../../ds/Icon.svelte';
  import IconButton from '../../ds/IconButton.svelte';
  import Skeleton from '../../ds/Skeleton.svelte';

  let clock = $state(nowTs());
  $effect(() => {
    const id = setInterval(() => (clock = nowTs()), 30_000);
    return () => clearInterval(id);
  });

  const today = $derived(dayNo(clock));
  const filtering = $derived(active(afishaFilter));

  // published events still running or upcoming, sorted by start, filtered
  const all = $derived(filterEvents(data.events.filter((e) => e.status === 'published' && endOf(e) > clock), afishaFilter)
    .sort((a, b) => a.startsAt - b.startsAt));

  interface DayGroup { day: number; label: string; events: EventCard[] }
  const days = $derived.by((): DayGroup[] => {
    const map = new Map<number, EventCard[]>();
    for (const e of all) {
      const d = Math.max(dayNo(e.startsAt), isLive(e, clock) ? today : dayNo(e.startsAt));
      const arr = map.get(d);
      if (arr) arr.push(e); else map.set(d, [e]);
    }
    return [...map.entries()].sort((a, b) => a[0] - b[0]).map(([d, events]) => ({
      day: d, label: relDay(events[0].startsAt, clock), events,
    }));
  });

  // the hero: the first live event, else the soonest upcoming
  const hero = $derived(all.find((e) => isLive(e, clock)) ?? all[0] ?? null);
  // rest: everything after the hero (deduplicated)
  const rest = $derived(days.map((g) => ({
    ...g,
    events: g.events.filter((e) => e !== hero),
  })).filter((g) => g.events.length > 0));

  // today summary: "3 events · next in 25 min"
  const todayEvents = $derived(all.filter((e) => dayNo(e.startsAt) === today || isLive(e, clock)));
  const nextSoon = $derived(todayEvents.find((e) => e.startsAt > clock));
  const summaryText = $derived.by(() => {
    if (!todayEvents.length) return '';
    const n = todayEvents.length;
    const word = n + ' ' + t('tab.afisha').toLowerCase();
    if (nextSoon) return word + ' · ' + soon(nextSoon.startsAt, clock);
    return word;
  });

  // the cover of the hero
  const heroCover = $derived(hero ? coverFor(hero.cover, 'card') : null);

  // warm the hero's image
  $effect(() => { if (heroCover?.url) warm([heroCover.url]); });

  function openEvent(e: EventCard, ev: MouseEvent) {
    sheets.event(e.id, (ev.currentTarget as HTMLElement)?.closest('.ev')?.querySelector('.poster'));
  }
  function quickGo(e: EventCard) {
    if (goingBusy.has(e.id) || goingPending.has(e.id)) return;
    toggleGoing(e.id);
  }

  function friendFaces(e: EventCard): PersonRef[] {
    return e.friends?.slice(0, 3) ?? [];
  }

  const coverSrc = (e: EventCard) => coverFor(e.cover, 'list')?.url;
</script>

<div class="ds page scroll">
  <div class="safe-top"></div>

  <!-- top bar: date caption, title, search + avatar -->
  <TopBar caption={relDay(clock)} title={t('tab.afisha')}>
    {#snippet trailing()}
      <IconButton icon="search" label="Search" onclick={() => sheets.search()} />
      {#if session.me}<button class="av" onclick={() => goTab('profile')} aria-label={t('tab.profile')}>
        <Avatar name={session.me.name} src={session.me.avatar ?? undefined} size="s" />
      </button>{/if}
    {/snippet}
  </TopBar>

  <!-- day summary: a glanceable "your day" strip -->
  {#if summaryText && !filtering}
    <div class="summary">
      <span class="sum-dot"></span>
      <span class="sum-text">{summaryText}</span>
    </div>
  {/if}

  <!-- hero card: the one big event -->
  {#if hero}
    <section class="hero-section" aria-label={hero.title}>
      <button class="hero-card"
        onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(hero.id))}
        onclick={() => sheets.event(hero.id)}
        aria-label={hero.title}>
        <div class="hero-cover">
          {#if heroCover?.url}
            <Cover src={heroCover.url} alt={hero.title} ratio="hero" scrim="bottom" />
          {:else}
            <div class="hero-empty" style:--c={hero.color}>
              <Emoji name={hero.emoji ?? 'sparkles_3d'} size={72} />
            </div>
          {/if}
          <div class="hero-badges">
            {#if isLive(hero, clock)}
              <Badge variant="live" label="Live" />
            {/if}
            {#if hero.my?.status === 'going'}
              <Badge variant="on-media" label={t('event.youGo')} />
            {/if}
          </div>
        </div>
        <div class="hero-words">
          <span class="hero-eyebrow">{time(hero.startsAt)} · {hero.place}</span>
          <h2 class="hero-title">{hero.title}</h2>
          <div class="hero-lock">
            <Avatar name={hero.org.short || hero.org.name} src={hero.org.logo ?? undefined} size="s" />
            <span class="hero-org">{hero.org.short || hero.org.name}</span>
            {#if !hero.my || hero.my.status === 'cancelled'}
              <span class="hero-action">
                <Button size="s" variant="primary" loading={goingBusy.has(hero.id)} onclick={(ev) => { ev.stopPropagation(); quickGo(hero); }}>{hero.price ? `${hero.price} ₸` : t('event.go')}</Button>
              </span>
            {:else}
              <span class="hero-check"><Icon name="check" size="s" /></span>
            {/if}
          </div>
        </div>
      </button>
    </section>
  {/if}

  <!-- timeline: day groups, each with event rows -->
  {#if rest.length}
    <div class="timeline">
      {#each rest as group (group.day)}
        <div class="day-group">
          <div class="day-label">
            <span class="day-text">{group.label}</span>
          </div>
          {#each group.events as e (e.id)}
            <div class="ev" role="button" tabindex="0"
              onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))}
              onclick={(ev) => openEvent(e, ev)}
              onkeydown={(k) => { if (k.key === 'Enter' || k.key === ' ') { k.preventDefault(); sheets.event(e.id); } }}>
              <div class="ev-time">
                <span class="ev-hour">{time(e.startsAt)}</span>
                {#if isLive(e, clock)}<span class="ev-live"></span>{/if}
              </div>
              <div class="ev-line"></div>
              <div class="ev-body">
                <div class="ev-top">
                  <div class="ev-info">
                    <span class="ev-title">{e.title}</span>
                    <span class="ev-meta">
                      {e.org.short || e.org.name}{#if e.place} · {e.place}{/if}
                    </span>
                  </div>
                  {#if e.cover}
                    <div class="poster">
                      <Cover src={coverSrc(e)} alt={e.title} ratio="compact" round="sm" lazy />
                    </div>
                  {/if}
                </div>
                <!-- friends going + action -->
                <div class="ev-foot">
                  {#if friendFaces(e).length}
                    <div class="ev-faces">
                      {#each friendFaces(e) as f}
                        <Avatar name={f.name} src={f.avatar ?? undefined} size="s" />
                      {/each}
                      {#if (e.friends?.length ?? 0) > 3}
                        <span class="ev-more">+{(e.friends?.length ?? 0) - 3}</span>
                      {/if}
                    </div>
                  {/if}
                  {#if e.my?.status === 'going'}
                    <span class="ev-going"><Icon name="check" size="s" /></span>
                  {:else if !e.my || e.my.status === 'cancelled'}
                    <button class="ev-go" onclick={(ev) => { ev.stopPropagation(); quickGo(e); }} aria-label={t('event.go')}>
                      {#if goingBusy.has(e.id)}<span class="ev-spin"></span>
                      {:else}{e.price ? `${e.price} ₸` : t('event.go')}{/if}
                    </button>
                  {/if}
                </div>
              </div>
            </div>
          {/each}
        </div>
      {/each}
    </div>
  {/if}

  <!-- loading state -->
  {#if !data.eventsReady}
    <div class="loading">
      <Skeleton shape="hero" />
      <div class="sk-rows">
        {#each Array(4) as _}
          <div class="sk-row">
            <Skeleton shape="line" width="30%" />
            <Skeleton shape="line" width="80%" />
            <Skeleton shape="line" width="50%" />
          </div>
        {/each}
      </div>
    </div>
  {/if}

  <!-- empty state -->
  {#if data.eventsReady && !all.length}
    <EmptyState icon="calendar" title={t('feed.empty')} />
  {/if}

  <div class="tail"></div>
</div>

<style>
  .page { position: absolute; inset: 0; --gutter: var(--space-4); padding-top: var(--safe-top); } /* its own scrolling box, as the live Afisha: else the week never scrolls and its end stays under the dock */
  .safe-top { height: var(--safe-top); }

  /* summary strip */
  .summary {
    display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2) var(--gutter) var(--space-3);
  }
  .sum-dot {
    width: var(--space-2); height: var(--space-2); border-radius: var(--radius-full);
    background: var(--color-accent); flex: none;
  }
  .sum-text { font: var(--type-callout); color: var(--color-text-2); font-variant-numeric: tabular-nums; }

  .av {
    display: flex; border: 0; margin: 0; padding: 0; background: none; cursor: pointer;
    -webkit-tap-highlight-color: transparent;
  }

  /* hero */
  .hero-section { padding: 0 var(--gutter) var(--space-6); }
  .hero-card {
    position: relative; display: flex; flex-direction: column; width: 100%; border: 0; margin: 0; padding: 0;
    border-radius: var(--radius-lg); overflow: hidden; background: var(--color-surface-1); cursor: pointer;
    -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard);
  }
  .hero-card:active { transform: scale(var(--press-scale-card)); }
  .hero-card:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .hero-cover { position: relative; }
  .hero-empty {
    aspect-ratio: var(--ratio-hero); background: var(--c, var(--color-surface-2)); display: grid; place-items: center;
  }
  .hero-badges {
    position: absolute; top: var(--space-3); left: var(--space-3);
    display: flex; gap: var(--space-1); z-index: var(--z-sticky);
  }
  .hero-words {
    display: flex; flex-direction: column; gap: var(--space-1);
    padding: var(--space-3) var(--space-4) var(--space-4);
  }
  .hero-eyebrow {
    font: var(--type-caption); color: var(--color-text-2); font-variant-numeric: tabular-nums;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .hero-title {
    margin: 0; font: var(--type-title-1); letter-spacing: var(--tracking-display); color: var(--color-text-1); text-wrap: balance;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .hero-lock {
    display: flex; align-items: center; gap: var(--space-2);
    margin-top: var(--space-2); padding-top: var(--space-2);
    border-top: var(--hairline) solid var(--color-separator);
  }
  .hero-org {
    flex: 1; min-width: 0; font: var(--type-callout); color: var(--color-text-2);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .hero-action { flex: none; }
  .hero-check { display: inline-flex; color: var(--color-text-2); }

  /* timeline */
  .timeline { padding: 0 var(--gutter); }
  .day-group { margin-bottom: var(--space-6); }
  .day-label { padding: var(--space-2) 0 var(--space-3); }
  .day-text { font: var(--type-callout-strong); color: var(--color-text-2); }

  .ev {
    display: flex; gap: var(--space-3); padding: var(--space-3) 0; cursor: pointer; position: relative;
    -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard);
  }
  .ev:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .ev:focus-visible { outline: none; box-shadow: var(--focus-ring); border-radius: var(--radius-sm); }
  /* hairline between events */
  .ev:not(:last-child)::after {
    content: ''; position: absolute; bottom: 0;
    left: calc(var(--space-10) + var(--space-3)); right: 0;
    border-bottom: var(--hairline) solid var(--color-separator);
  }

  .ev-time {
    flex: none; width: var(--space-10); display: flex; flex-direction: column;
    align-items: flex-end; gap: var(--space-1); padding-top: var(--space-0-5);
  }
  .ev-hour { font: var(--type-callout); color: var(--color-text-1); font-variant-numeric: tabular-nums; }
  .ev-live {
    width: var(--dot-live); height: var(--dot-live); border-radius: var(--radius-full);
    background: var(--color-danger); animation: pulse var(--pulse-dur) var(--ease-standard) infinite;
  }
  @keyframes pulse { 50% { opacity: var(--disabled-opacity); } }

  .ev-line {
    flex: none; width: var(--hairline); background: var(--color-separator);
    align-self: stretch; margin: var(--space-1) 0;
  }

  .ev-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--space-2); }
  .ev-top { display: flex; gap: var(--space-3); }
  .ev-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--space-0-5); }
  .ev-title {
    font: var(--type-body-strong); color: var(--color-text-1);
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .ev-meta {
    font: var(--type-caption); color: var(--color-text-2);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }

  .poster { flex: none; width: var(--space-12); border-radius: var(--radius-sm); overflow: hidden; }

  .ev-foot { display: flex; align-items: center; gap: var(--space-2); min-height: var(--space-6); }
  .ev-faces { display: flex; align-items: center; flex: 1; }
  .ev-faces :global(.av) { margin-left: calc(-1 * var(--space-1)); }
  .ev-faces :global(.av:first-child) { margin-left: 0; }
  .ev-more { font: var(--type-micro); color: var(--color-text-3); margin-left: var(--space-1); }
  .ev-going { display: inline-flex; color: var(--color-text-2); margin-left: auto; }
  .ev-go {
    flex: none; height: var(--control-s); padding: 0 var(--space-3);
    border: 0; margin: 0; margin-left: auto;
    border-radius: var(--radius-full); background: var(--color-fill-2); color: var(--color-text-1);
    font: var(--type-caption-strong); cursor: pointer; -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .ev-go:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .ev-go::before { content: ''; position: absolute; inset: calc((var(--control-s) - var(--size-hit)) / 2) 0; }
  .ev-spin {
    display: inline-block; width: var(--icon-s); height: var(--icon-s); border-radius: var(--radius-full);
    border: var(--space-0-5) solid var(--color-text-3); border-top-color: var(--color-text-1);
    animation: spin var(--dur-slow) linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* loading */
  .loading { padding: 0 var(--gutter); display: flex; flex-direction: column; gap: var(--space-4); }
  .sk-rows { display: flex; flex-direction: column; gap: var(--space-5); }
  .sk-row { display: flex; flex-direction: column; gap: var(--space-1); }

  .tail { height: var(--island-clearance); }
</style>
