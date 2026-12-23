<script lang="ts">
  // The Afisha, version A (?afisha=a, kept for the session): one line of time. Each event stands on it once, at its own
  // hour, between my classes of that day; its poster hangs under it at the poster's own shape, never cut and never in
  // a box. Days with something on are the strip at the top. Built from line.ts.
  // shortcut: a link switch for the owner to compare; the version he picks moves into screens/afisha and this goes
  import { onMount } from 'svelte';
  import type { EventCard } from '../../lib/api';
  import { data, toggleGoing, toggleSaved, goingBusy, loadAfisha, prefetchEvent, classKey, skipped } from '../../lib/state/data.svelte';
  import { openers } from '../../lib/state/openers';
  import { session } from '../../lib/state/session.svelte';
  import { classesVisible } from '../../lib/state/afisha.svelte';
  import { classesOn } from '../../lib/classes';
  import { isLive } from '../../lib/eventTime';
  import { shortOf } from '../../lib/short';
  import { t, placeOf, subjectOf, money, friendsLine } from '../../lib/i18n/index.svelte';
  import { time, nowTs, dayNo, weekday, weekdayShort, parts, dayMonthShort, duration, multiDay, daySpan, OFFSET } from '../../lib/time';
  import { calm } from '../../ui/fold';
  import Avatar from '../../ds/Avatar.svelte';
  import Button from '../../ds/Button.svelte';
  import EmptyState from '../../ds/EmptyState.svelte';
  import IconButton from '../../ds/IconButton.svelte';
  import Skeleton from '../../ds/Skeleton.svelte';
  import { build, mine } from './line';

  let now = $state(nowTs());
  let root: HTMLElement;
  const still = calm();
  onMount(() => {
    try { sessionStorage.setItem('kbtu.afisha', 'a'); } catch { /* blocked: the link alone */ }
    const tick = setInterval(() => (now = nowTs()), 30_000);
    return () => clearInterval(tick);
  });

  const today = $derived(dayNo(now));
  const showClasses = $derived(classesVisible(session.me?.id));
  const line = $derived(build(data.events,
    (d) => (showClasses ? classesOn(data.schedule, d).filter((s) => !skipped.has(classKey(d, s.c))) : []), now));
  const nothing = $derived(!line.later.length && !line.days.some((d) => d.items.some((it) => it.k === 'event'))); // classes alone: a quiet week
  const loading = $derived(!data.eventsReady && !data.events.length);
  const failed = $derived(data.error && !data.events.length);

  const noon = (d: number) => d * 86400 - OFFSET + 12 * 3600;
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  const dayWord = (d: number) => (d === today ? t('common.today') : d === today + 1 ? t('common.tomorrow') : cap(weekday(noon(d))));
  const meta = (e: EventCard) => [multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : '', placeOf(e.place, e.online),
    e.coHost ? `${shortOf(e.org)} × ${shortOf(e.coHost)}` : shortOf(e.org)].filter(Boolean).join(' · ');
  // a poster keeps its own shape; only a banner or a strip is trimmed to a sane one
  const shape = (m: { w: number; h: number }) => Math.min(2.4, Math.max(0.56, m.w && m.h ? m.w / m.h : 1.5));
  const full = (e: EventCard) => e.seats != null && e.taken >= e.seats;
  const open = (e: EventCard, ev: Event) => void openers.event(e.id, ev.currentTarget as Element);

  function toDay(d: number): void {
    const el = root.querySelector(`[data-day="${d}"]`) ?? root.querySelector('[data-day="later"]');
    el?.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' });
  }
</script>

{#snippet head(d: number, first: boolean)}
  <header class="day" class:first data-day={d}>
    <svelte:element this={first ? 'h1' : 'h2'} class="word">{dayWord(d)}{#if d > today + 1}&nbsp;<span class="num">{parts(noon(d)).d}</span>{/if}</svelte:element>
    {#if first}
      <span class="news">
        <IconButton icon="bell" label={t('page.news')} onclick={() => void openers.news()} />
        {#if session.me?.counters.unreadBroadcasts}<span class="dot" aria-hidden="true"></span>{/if}
      </span>
    {/if}
  </header>
{/snippet}

{#snippet acts(e: EventCard)}
  <div class="acts">
    {#if e.status === 'cancelled'}
      <span class="gone">{t('event.cancelled')}</span>
    {:else}
      {#if e.my?.status === 'going'}
        <Button size="s" icon="ticket" onclick={() => void openers.ticket(e.id)}>{t('event.ticket')}</Button>
      {:else if e.my?.status === 'hold'}
        <Button size="s" variant="primary" onclick={() => void openers.pay(e.id)}>{money(e.price ?? 0)}</Button>
      {:else if e.my?.status === 'waitlist'}
        <Button size="s" onclick={(ev) => open(e, ev)}>{t('att.waitlist')}</Button>
      {:else if e.externalUrl || e.guestHost}
        <!-- its tickets are on the host's site: the sheet has the link -->
      {:else if full(e)}
        <Button size="s" onclick={(ev) => open(e, ev)}>{t('event.full')}</Button>
      {:else}
        <Button size="s" loading={goingBusy.has(e.id)} onclick={() => toggleGoing(e.id, (c) => void openers.pay(c.id))}>
          {e.price ? t('event.goPrice', { price: money(e.price) }) : t('event.go')}
        </Button>
      {/if}
      <IconButton size="s" icon="bookmark" fill={e.saved} label={t(e.saved ? 'event.saved' : 'event.save')} onclick={() => toggleSaved(e.id)} />
    {/if}
  </div>
{/snippet}

<div class="ds page scroll afa" class:still bind:this={root}>
  {#if loading}
    <div class="day first" aria-busy="true"><Skeleton shape="title" width="40%" label={t('tab.afisha')} /></div>
    <ol class="line">
      {#each [1.5, 0, 0.7] as r, i (i)}
        <li class="row">
          <div class="rail"><Skeleton width="70%" /><span class="thread"></span></div>
          <div class="body">
            <Skeleton shape="title" width={i === 1 ? '60%' : '85%'} /><Skeleton width="50%" />
            {#if r}<span class="ph" style:--r={r}></span>{/if}
          </div>
        </li>
      {/each}
    </ol>
  {:else if failed}
    <EmptyState icon="calendar" title={t(data.offline ? 'common.offline' : 'common.error')} action={t('common.retry')} onaction={() => void loadAfisha()} />
  {:else}
    {@render head(line.days[0]?.d ?? today, true)}
    {#if !nothing}
      <nav class="strip" aria-label={t('afa.days')}>
        {#each line.strip as s (s.d)}
          <button class="sd" class:now={s.d === today} class:mine={s.mine} disabled={!s.n && !line.days.some((x) => x.d === s.d)}
                  aria-label="{weekday(noon(s.d))}, {dayMonthShort(noon(s.d))}" onclick={() => toDay(s.d)}>
            <span class="wd">{weekdayShort(noon(s.d))}</span>
            <span class="dn">{parts(noon(s.d)).d}</span>
            <span class="dots" aria-hidden="true">{#each [0, 1, 2].slice(0, s.n) as k (k)}<i></i>{/each}</span>
          </button>
        {/each}
      </nav>
    {/if}

    {#each line.days as day, di (day.d)}
      {#if di > 0}{@render head(day.d, false)}{/if}
      <ol class="line">
        {#each day.items as it, i (it.k === 'event' ? `e${it.e.id}` : `${it.k}${it.at}`)}
          {#if it.k === 'class'}
            <li class="row cls" style:--i={Math.min(8, di * 2 + i)}>
              <div class="rail"><time class="at">{#if it.s.b <= now}<span class="live" role="img" aria-label={t('acad.now')}></span>{/if}{it.s.c.begins}</time><span class="thread"></span></div>
              <button class="body tap one" onclick={() => void openers.week()}>
                <span class="subj">{subjectOf(it.s.c)}</span>{#if it.s.c.room}<span class="room">{it.s.c.room}</span>{/if}
              </button>
            </li>
          {:else if it.k === 'gap'}
            <li class="row gap" style:--i={Math.min(8, di * 2 + i)}>
              <div class="rail"><span class="thread"></span></div>
              <p class="body free">{t('afa.gap', { d: duration(it.len) })}</p>
            </li>
          {:else}
            {@const e = it.e}
            {@const live = isLive(e, now)}
            <li class="row ev" class:mine={mine(e)} style:--i={Math.min(8, di * 2 + i)}>
              <div class="rail">
                <time class="at">{#if live}<span class="live" role="img" aria-label={t('acad.now')}></span>{/if}{#if dayNo(e.startsAt) === day.d}{time(e.startsAt)}{/if}</time>
                <span class="thread"></span>
                {#if e.friends.length}
                  <span class="pals" role="img" aria-label={friendsLine(e.friends.map((f) => f.name))}>
                    {#each e.friends.slice(0, 2) as f (f.id)}<Avatar size="xs" name={f.name} src={f.avatar ?? undefined} />{/each}
                  </span>
                {/if}
              </div>
              <div class="body">
                <button class="tap open" onpointerdown={() => prefetchEvent(e.id)} onclick={(ev) => open(e, ev)}>
                  {#if e.guestHost}<span class="out">{t('afa.outside')} · {e.guestHost}</span>{/if}
                  <span class="title" class:big={!e.cover} class:off={e.status === 'cancelled'}>{e.title}</span>
                  <span class="meta">{meta(e)}</span>
                  {#if it.clash && !mine(e)}<span class="note">{t('afa.clash', { subject: subjectOf(it.clash) })}</span>{/if}
                  {#if e.cover}
                    <img class="pic" src={e.cover.url} alt="" width={e.cover.w} height={e.cover.h} style:--r={shape(e.cover)}
                         loading={di === 0 && i < 3 ? 'eager' : 'lazy'} decoding="async" />
                  {/if}
                </button>
                {@render acts(e)}
              </div>
            </li>
          {/if}
        {/each}
      </ol>
    {/each}

    {#if nothing}
      <ol class="line">
        <li class="row"><div class="rail"><span class="thread"></span></div>
          <div class="body quiet"><span class="title">{t('afa.quiet')}</span><span class="meta">{t('afa.quietText')}</span></div></li>
      </ol>
    {/if}

    {#if line.later.length}
      <header class="day" data-day="later"><h2 class="word">{t('afa.later')}</h2></header>
      <ol class="line">
        {#each line.later as e (e.id)}
          <li class="row far" class:mine={mine(e)}>
            <div class="rail"><time class="at">{dayMonthShort(e.startsAt)}</time></div>
            <button class="body tap" onpointerdown={() => prefetchEvent(e.id)} onclick={(ev) => open(e, ev)}>
              <span class="subj strong" class:off={e.status === 'cancelled'}>{e.title}</span>
              <span class="meta">{time(e.startsAt)} · {meta(e)}</span>
            </button>
          </li>
        {/each}
      </ol>
    {/if}

    <footer class="more">
      <Button variant="ghost" size="s" icon="image" onclick={() => void openers.gallery()}>{t('gallery.title')}</Button>
      <Button variant="ghost" size="s" onclick={() => void openers.games(false)}>{t('games.title')}</Button>
    </footer>
  {/if}
</div>

<style>
  .afa { height: 100%; padding: var(--page-top) var(--gutter) 0; color: var(--color-text-1); display: flex; flex-direction: column;
    --rail: calc(var(--space-12) + var(--space-2)); }
  .afa > * { width: 100%; max-width: var(--content-max); margin-inline: auto; flex: none; }

  .day { display: flex; align-items: center; justify-content: space-between; min-height: var(--control-m);
    margin-top: var(--space-8); margin-bottom: var(--space-3); scroll-margin-top: var(--page-top); }
  .day.first { margin-top: 0; }
  .word { margin: 0; font: var(--type-title-2); letter-spacing: var(--tracking-title); }
  .first .word { font: var(--type-display); letter-spacing: var(--tracking-display); }
  .num { color: var(--color-text-3); font-variant-numeric: tabular-nums; }
  .news { position: relative; display: grid; margin-inline-end: calc(-1 * var(--space-2)); }
  .dot { position: absolute; top: var(--space-2); right: var(--space-2); width: var(--dot-tab); height: var(--dot-tab);
    border-radius: var(--radius-full); background: var(--color-danger); pointer-events: none; }

  /* two weeks, seven in view: a dot per event, the days of mine brighter */
  .strip { display: flex; width: auto; max-width: none; margin: 0 calc(-1 * var(--gutter)) var(--space-6); padding-inline: var(--gutter);
    overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity; scroll-padding-inline: var(--gutter); }
  .strip::-webkit-scrollbar { display: none; }
  .sd { flex: 0 0 calc(100% / 7); display: grid; justify-items: center; gap: var(--space-1); padding: var(--space-1) 0; min-height: var(--control-l);
    border: 0; background: none; color: var(--color-text-1); cursor: pointer; scroll-snap-align: start; -webkit-tap-highlight-color: transparent; }
  .sd:disabled { color: var(--color-text-disabled); cursor: default; }
  .wd { font: var(--type-micro); letter-spacing: var(--tracking-micro); color: var(--color-text-3); }
  .sd:disabled .wd { color: inherit; }
  .dn { display: grid; place-items: center; width: var(--control-s); height: var(--control-s); border-radius: var(--radius-full);
    font: var(--type-callout-strong); font-variant-numeric: tabular-nums; }
  .now .dn { background: var(--color-accent); color: var(--color-on-accent); }
  .dots { display: flex; gap: var(--space-0-5); height: var(--space-1); }
  .dots i { width: var(--space-1); height: var(--space-1); border-radius: var(--radius-full); background: var(--color-text-3); }
  .mine .dots i { background: var(--color-text-1); }
  .sd:active:not(:disabled) .dn { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }

  .line { list-style: none; margin: 0; padding: 0; }
  .row { display: grid; grid-template-columns: var(--rail) minmax(0, 1fr); column-gap: var(--space-3); --pad: var(--space-6); padding-bottom: var(--pad);
    animation: rise var(--dur-base) var(--ease-out) backwards; animation-delay: calc(var(--i, 0) * var(--dur-instant) / 3); }
  .cls, .gap, .far { --pad: var(--space-4); }
  .far { animation: none; }
  @keyframes rise { from { opacity: 0; transform: translateY(var(--space-3)); } }
  .still .row { animation: none; }
  @media (prefers-reduced-motion: reduce) { .row { animation: none; } }

  /* the rail: the hour, then the thread down to the next hour; friends going stand at its end */
  .rail { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); margin-bottom: calc(var(--space-2) - var(--pad)); }
  .at { display: flex; align-items: center; gap: var(--space-1); min-height: calc(var(--space-6) - var(--space-0-5));
    font: var(--type-caption-strong); font-variant-numeric: tabular-nums; color: var(--color-text-2); white-space: nowrap; }
  .cls .at { color: var(--color-text-3); font: var(--type-caption); min-height: var(--space-5); }
  .mine .at { color: var(--color-text-1); }
  .thread { flex: 1; width: var(--space-0-5); min-height: var(--space-2); margin-inline-start: var(--space-4); border-radius: var(--radius-full); background: var(--color-separator); }
  .mine .thread { background: var(--color-text-1); }
  .line > .row:last-child:not(.ev) .thread { visibility: hidden; } /* an event's thread runs down its poster: my own is bright */
  .line > .row:last-child .rail { margin-bottom: 0; }
  .live { width: var(--dot-live); height: var(--dot-live); border-radius: var(--radius-full); background: var(--color-danger);
    animation: pulse var(--pulse-dur) var(--ease-standard) infinite; }
  @keyframes pulse { 50% { opacity: var(--disabled-opacity); } }
  .pals { display: flex; margin-inline-start: calc(var(--space-1) + var(--space-0-5)); }
  .pals > :global(* + *) { margin-inline-start: calc(-1 * var(--space-2)); }

  .tap { display: block; width: 100%; padding: 0; border: 0; background: none; color: inherit; text-align: start; cursor: pointer;
    -webkit-tap-highlight-color: transparent; border-radius: var(--radius-xs);
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard); }
  .tap:active { transform: scale(var(--press-scale-card)); opacity: var(--press-opacity); }
  .tap:focus-visible, .sd:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .open > * { display: block; }
  .out { font: var(--type-caption-strong); color: var(--color-text-2); margin-bottom: var(--space-0-5); }
  .title { font: var(--type-headline); text-wrap: balance; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  /* no poster: the name is the poster */
  .title.big { font: var(--type-title-2); letter-spacing: var(--tracking-title); -webkit-line-clamp: 3; line-clamp: 3; }
  .off { text-decoration: line-through; color: var(--color-text-3); }
  .meta { font: var(--type-callout); color: var(--color-text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .note { font: var(--type-caption); color: var(--color-warning); margin-top: var(--space-0-5); }
  .pic { --tall: calc(var(--space-16) * 5); width: min(100%, calc(var(--tall) * var(--r))); height: auto; aspect-ratio: var(--r);
    object-fit: cover; margin-top: var(--space-3); border-radius: var(--radius-sm); background: var(--color-surface-2); }
  .ph { display: block; width: min(100%, calc(var(--space-16) * 5 * var(--r))); aspect-ratio: var(--r); margin-top: var(--space-3);
    border-radius: var(--radius-sm); background: var(--color-fill-1); }
  .acts { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-3); min-height: var(--control-s); }
  .gone { font: var(--type-caption-strong); color: var(--color-danger); }

  .one { position: relative; display: flex; align-items: baseline; gap: var(--space-2); min-height: var(--space-5); }
  .one::after { content: ''; position: absolute; inset: calc(-1 * var(--space-2)) 0; } /* a finger's room around one line */
  .subj { font: var(--type-callout); color: var(--color-text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .subj.strong { display: block; font: var(--type-callout-strong); color: var(--color-text-1); }
  .subj.off { color: var(--color-text-3); }
  .far .meta { display: block; font: var(--type-caption); }
  .room { flex: none; font: var(--type-caption); color: var(--color-text-3); font-variant-numeric: tabular-nums; }
  .free { margin: 0; font: var(--type-caption); color: var(--color-text-3); }
  .quiet { display: grid; gap: var(--space-1); padding-bottom: var(--space-6); }
  .quiet .meta { white-space: normal; }

  .more { display: flex; gap: var(--space-2); margin-top: var(--space-8); padding-bottom: var(--space-6); margin-inline-start: calc(-1 * var(--space-3)); }
</style>
