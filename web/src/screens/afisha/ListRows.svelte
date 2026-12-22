<script lang="ts" module>
  import type { ClassItem, EventCard, Post } from '../../lib/api';
  export type Item = { key: string; at: number } & ({ c: ClassItem; end: number } | { e: EventCard } | { p: Post });
</script>

<script lang="ts">
  import type { Snippet } from 'svelte';
  import Clock from '@lucide/svelte/icons/clock';
  import MapIcon from '@lucide/svelte/icons/map';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import Bookmark from '@lucide/svelte/icons/bookmark';
  import UsersRound from '@lucide/svelte/icons/users-round';
  import { prefetchEvent } from '../../lib/state/data.svelte';
  import { skipped, skipClass } from '../../lib/state/skips';
  import { touchAhead } from '../../lib/touch';
  import { areaOn } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money, subjectOf } from '../../lib/i18n/index.svelte';
  import { lessonKind } from '../../lib/i18n/subjects';
  import { dayNo, nowTs, dayMonthShort, soon, time, multiDay, daySpan } from '../../lib/time';
  import { floorOf, atDorm, DORM_2GIS, atBldg2, bldg2Room, BLDG2_2GIS, awayOf } from '../../lib/map';
  import { openLink } from '../../lib/tg';
  import { nameOf } from '../../lib/short';
  import { inner } from '../../lib/perms';
  import CastingCard from '../../ui/CastingCard.svelte';
  import EventPlace from '../../ui/EventPlace.svelte';
  import Poster from '../../ui/Poster.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import TwoGisMark from '../../ui/TwoGisMark.svelte';
  import Button from '../../ui/Button.svelte';

  type ClassMoment = { key: string; b: number; e: number };
  let { items, now, live, next, castIn, status, tickets = false, tix = false }: {
    items: Item[]; now: number; live?: ClassMoment | null; next?: ClassMoment | null;
    castIn?: Map<number, Post>; status: Snippet<[EventCard]>; tickets?: boolean; tix?: boolean;
  } = $props();
  function castLine(p: Post, e: EventCard): string {
    const c = p.casting!, until = dayNo(c.to) === dayNo(c.from) ? time(c.to) : `${dayMonthShort(c.to)}, ${time(c.to)}`;
    // begins after the event does and not yet: its own hours; else what's left of it
    const when = c.from > e.startsAt && c.from > nowTs() ? `${t('casting.offline')} · ${time(c.from)}–${until}` : t('casting.inEventTill', { time: until });
    return c.place ? `${when} · ${c.place}` : when;
  }
  const openCast = (p: Post) => sheets.stories([{ org: p.org, items: [{ post: p }], unread: false, cast: false }], 0);
</script>

{#snippet clRow(it: Extract<Item, { c: ClassItem }>)}
                  {@const k = lessonKind(it.c.kind)}
                  <!-- a class: a slim row, its start where the covers are; a tap: "I won't go" (the capsule leaves it out), or back -->
                  {@const isLive = it.key === live?.key}
                  <div class="row cl" class:done={it.end < now} class:skip={skipped.has(it.key)} class:live={isLive}>
                    <button class="hit" aria-label={it.c.begins + '–' + it.c.ends + ' · ' + subjectOf(it.c) + ' · ' + t(skipped.has(it.key) ? 'skip.cancel' : 'skip.ok')} aria-pressed={skipped.has(it.key)} onclick={() => void skipClass(it.key, it.c)}></button>
                    <!-- one thin line between the events (the heroes): start over a small dim end in the covers' column (a double
                         class reads 10:00 / 11:50), subject, kind, room -->
                    <span class="cl-t num"><b>{it.c.begins}</b>{it.c.ends}</span>
                    <!-- the timetable's own name, the same as the capsule's (the short "PE" here, in full there) -->
                    <span class="cl-s"><b class="ellipsis">{subjectOf(it.c)}</b>
                      <small>{#if isLive && live}<span class="soon num">{t('list.nowLeft', { n: Math.max(1, Math.ceil((live.e - now) / 60)) })}</span>
                        {:else if it.key === next?.key && next}<span class="soon num">{t('cap.inMin', { n: Math.ceil((next.b - now) / 60) })}</span>
                        {:else if k}<i class="cl-k {k}">{t(`list.kind.${k}Long`)}</i>{:else if it.c.kind}{it.c.kind}{/if}{#if skipped.has(it.key)}&nbsp;· {t('skip.tag')}{/if}</small></span>
                    {#if isLive && live}<i class="prog" style="width:calc((100% - 90px) * {Math.min(1, (now - live.b) / Math.max(60, live.e - live.b))})"></i>{/if}
                    {#if areaOn('map') && floorOf(it.c.room) != null}<span class="cl-r on"><Button kind="tinted" size="s" onclick={() => sheets.map(it.c.room!)}>{#snippet icon()}<MapIcon size={14} />{/snippet}{it.c.room}</Button></span>
                    {:else if atBldg2(it.c.room)}<span class="cl-r on" title={it.c.room}><Button kind="tinted" size="s" onclick={() => openLink(BLDG2_2GIS)}>{#snippet icon()}<TwoGisMark size={14} />{/snippet}{[bldg2Room(it.c.room!), t('list.bldg2')].filter(Boolean).join(' · ')}</Button></span>
                    {:else if atDorm(it.c.room)}<span class="cl-r on" title={it.c.room}><Button kind="tinted" size="s" onclick={() => openLink(DORM_2GIS)}>{#snippet icon()}<TwoGisMark size={14} />{/snippet}{t('list.dorm')}</Button></span>
                    {:else if awayOf(it.c.room)}{@const aw = awayOf(it.c.room)!}<span class="cl-r on" title={it.c.room}><Button kind="tinted" size="s" onclick={() => openLink(aw.url)}>{#snippet icon()}<TwoGisMark size={14} />{/snippet}{[t(`list.${aw.k}`), aw.room].filter(Boolean).join(' ')}</Button></span>
                    {:else if it.c.room}<span class="cl-r ellipsis">{it.c.room}</span>{/if}
                  </div>
{/snippet}

<div class="list" class:tix>
        {#each items as it (it.key)}
          {#if 'c' in it}{@render clRow(it)}
          {:else if 'p' in it}<CastingCard post={it.p} />
          {:else if tickets}
            {@const e = it.e}
        <div class="row mine">
          <button class="hit" onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))} onclick={(ev) => sheets.event(e.id, ev.currentTarget.parentElement?.querySelector('.poster'))} aria-label={e.title}></button>
          <Poster item={e} size={48} radius={12} />
          <span class="tx"><b class="ellipsis title">{e.title}</b>
            <span class="meta num"><span>{soon(e.startsAt, now)} · {multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}</span><EventPlace {e} pin /></span></span>
          <span class="end"><Button kind="secondary" size="s" onclick={() => sheets.ticket(e.id)}>{#snippet icon()}<QrCode size={15} />{/snippet}{t('event.ticket')}</Button></span>
        </div>
          {:else}
            {@const e = it.e}
            {@const cast = castIn?.get(e.id)}
            <!-- an event: Luma's row; a club's own event shows its team mark by the club -->
            <div class="row" class:cancelled={e.status === 'cancelled'}>
              <button class="hit" onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))} onclick={(ev) => sheets.event(e.id, ev.currentTarget.parentElement?.querySelector('.poster'))} aria-label={e.title}></button>
              <Poster item={e} size={64} radius={14} dim={e.status === 'cancelled'} />
              <span class="tx">
                <span class="org">{#if e.coHost}<span class="pair"><OrgLogo org={e.org} size={16} /><OrgLogo org={e.coHost} size={16} /></span><span class="ellipsis">{nameOf(e.org)} × {nameOf(e.coHost)}</span>{:else}<OrgLogo org={e.org} size={16} /><span class="ellipsis">{nameOf(e.org)}</span>{/if}{#if inner(e)}<UsersRound size={13} strokeWidth={2.2} />{/if}{#if e.saved && e.status !== 'cancelled'}<Bookmark class="sv" size={13} strokeWidth={2.4} fill="currentColor" aria-label={t('event.saved')} />{/if}</span>
                <b class="clamp-2 title">{e.title}</b>
                <span class="meta num">
                  <span><Clock size={14} strokeWidth={1.75} />{multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}</span>
                  <EventPlace {e} pin />
                  {#if e.price}<span>{money(e.price)}</span>{/if}
                </span>
                {#if cast}<button class="cast ellipsis" onclick={() => openCast(cast)}>{castLine(cast, e)}</button>{/if}
                <span class="sub">{@render status(e)}</span>
              </span>
            </div>
          {/if}
        {/each}
</div>

<style>
  .hit { position: absolute; inset: 0; z-index: 1; border-radius: inherit; }
  /* a day's rows: one grouped card (Opal's), a hairline between them inset to the text */
  .list { display: flex; flex-direction: column; padding: 0 var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); }
  .list:empty { display: none; }
  .list > :global(.cc) { margin: 10px 0; background: var(--surface-2); box-shadow: none; }
  .row { position: relative; display: flex; align-items: center; gap: 14px; padding: 14px 0; }
  .row + .row::before { content: ''; position: absolute; top: 0; left: 78px; right: 0; height: 0.5px; background: var(--separator); }
  .row.mine { padding: 10px 0; }
  .row.mine + .row.mine::before { left: 62px; }
  .row :global(.poster) { box-shadow: inset 0 0 0 1px var(--line); transition: transform var(--t-fast) var(--ease); }
  .row:has(> .hit:active) :global(.poster) { transform: scale(0.96); }
  .end { position: relative; z-index: 2; flex: none; }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; pointer-events: none; }
  .tx :global(button), .tx :global(a) { pointer-events: auto; }
  .org { display: flex; align-items: center; gap: 6px; min-width: 0; font: 500 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .org :global(.logo) { box-shadow: 0 0 0 1px var(--line); }
  /* a co-hosted event: both marks, the second over the first's edge (as ui/OrgTag) */
  .pair { display: flex; flex: none; }
  .pair :global(.logo + .logo) { margin-left: -5px; box-shadow: 0 0 0 1.5px var(--surface); }
  .org :global(svg) { flex: none; color: var(--accent-text); }
  .org :global(.sv) { color: var(--warning-text); } /* saved: the themed amber */
  .title { font: 700 var(--fs-card)/1.22 var(--font-text); letter-spacing: -0.015em; }
  .cancelled .title { text-decoration: line-through; color: var(--text-2); }
  .meta { display: flex; flex-wrap: wrap; gap: 2px 12px; min-width: 0; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .meta span { display: inline-flex; align-items: center; gap: 5px; min-width: 0; }
  .meta :global(svg) { flex: none; color: var(--text-3); }
  /* the club's casting inside its event: one line in the casting's green, its own tap over the row's (taller to the
     finger than it looks: padding, given back by the margin; the ellipsis clips, so no pseudo hit area) */
  .cast { position: relative; z-index: 2; display: block; max-width: 100%; margin: -6px 0; padding: 6px 0; text-align: left; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--success-text); }
  .cast:active { opacity: 0.6; }
  .sub { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .sub:empty { display: none; }
  /* a class: one thin line between the events; its start in the covers' column, the text on the titles' edge, the room
     at the row's end */
  .cl { min-height: 48px; padding: 6px 0; gap: 14px; cursor: pointer; }
  .cl.done, .cl.skip { opacity: 0.5; } /* "done", not "past": .past is the Past list's column (a finished class stood in a column) */
  .cl.skip .cl-s b { text-decoration: line-through; }
  /* the class on now: its start in the accent (that says "now"), what's left, a thin line of how far it's gone under the text */
  .cl.live .cl-t b { color: var(--accent-text); }
  .soon { font-weight: 600; color: var(--accent-text); }
  .prog { position: absolute; left: 78px; bottom: 0; height: 2px; border-radius: var(--r-full); background: var(--grad-accent); }
  .cl-t { flex: none; width: 64px; display: flex; flex-direction: column; align-items: center; gap: 3px; font: 500 var(--fs-cap)/1 var(--font-text); color: var(--text-3); }
  .cl-t b { font: 600 var(--fs-sub)/1 var(--font-text); color: var(--text-2); }
  /* one line: the subject yields (its ellipsis), the kind stays whole and leaves the subject at least 3em */
  .cl-s { flex: 1; min-width: 0; display: flex; align-items: baseline; gap: 6px; container-type: inline-size; }
  .cl-s b { flex: 0 1 auto; min-width: 0; font: 500 var(--fs-body)/1.3 var(--font-text); }
  .cl-s small { flex: none; max-width: calc(100% - 3em - 6px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: 500 var(--fs-cap)/1.2 var(--font-text); color: var(--text-3); }
  /* a narrow phone (320 px): the subject alone; the live time and its line, the capsule above, say the rest */
  @container (max-width: 120px) { .cl-s small { display: none; } }
  .cl-k { font-style: normal; }
  .cl-k.lecture { color: var(--accent-text); }
  .cl-k.practice { color: var(--success-text); }
  .cl-k.lab { color: var(--warning-text); }
  .cl-r { position: relative; z-index: 2; flex: none; max-width: 42%; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  /* a room in the main building opens the map on its floor; the dorm and the second building open 2GIS */
  .cl-r.on { display: flex; justify-content: flex-end; }
  .cl-r.on :global(.btn) { max-width: 100%; padding: 0 var(--s-3); } /* a little tighter: the subject's room */

</style>
