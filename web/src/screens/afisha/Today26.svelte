<script lang="ts">
  // The Afisha's first screen on the new design system (ds/, DESIGN.md; lib/ux.ts); List.svelte loads it in place of its
  // top row, hero, "Your events" and the timetable card, with the same data and taps: the organisations' circles, one
  // lead card with the real poster (never a drawn one), my ticket as a row, then what is on now and what comes soon. No
  // header of its own and no next-class row (owner, Dec 10): the bar above has the search and the places. Everything it
  // shows is the app's own data.
  // shortcut: the lead alone, picks #2 and #3 are not paged; the days' list under it is List.svelte's as it ships.
  // If this look wins, the list moves onto ds/ too and First.svelte goes.
  import type { Snippet } from 'svelte';
  import type { ChannelFeedPost, ClassItem, EventCard, Media, Post } from '../../lib/api';
  import type { Pick as HeroPick } from '../../lib/hero';
  import { goingBusy, prefetchEvent, toggleGoing } from '../../lib/state/data.svelte';
  import { touchAhead } from '../../lib/touch';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money, placeOf } from '../../lib/i18n/index.svelte';
  import { soon, time, multiDay, daySpan } from '../../lib/time';
  import { coverFor, focusPos } from '../../lib/photo';
  import { shortOf } from '../../lib/short';
  import Button from '../../ds/Button.svelte';
  import HeroCard from '../../ds/HeroCard.svelte';
  import ListGroup from '../../ds/ListGroup.svelte';
  import ListRow from '../../ds/ListRow.svelte';
  import MediaCard from '../../ds/MediaCard.svelte';

  // List.svelte's own shapes
  type Card = HeroPick & ({ e: EventCard } | { p: Post } | { f: ChannelFeedPost } | { cl: ClassItem; b: number; end: number });
  type Look = { item: { cover: Media | null; emoji: string; color: null }; color: string; title: string; lead: string; line: string; by: string; room: string | null; open: () => void };
  type Pic = { url: string; thumb: string; focus?: [number, number] | null };
  type Props = {
    searching: boolean; cards: Card[]; now: number;
    /** the events ahead or on, soonest first; my tickets but the lead's */
    events: EventCard[]; tickets: EventCard[]; askSched: boolean;
    look: (c: Exclude<Card, { e: EventCard }>) => Look; backOf: (c: Card) => { pic: Pic | null; color: string };
    canGo: (e: EventCard) => boolean; tap: (c: Card) => void; head: Snippet; circles: Snippet;
  };
  let { searching, cards, now, events, tickets, askSched, look, backOf, canGo, tap, head, circles }: Props = $props();

  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1); // a line's first letter ("tomorrow · 18:30" leads its card)
  const when = (e: EventCard) => `${soon(e.startsAt, now)} · ${multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}`;
  const where = (e: EventCard) => (e.place.trim() || e.online ? placeOf(e.place, e.online) : '');
  const by = (e: EventCard) => shortOf(e.org) + (e.coHost ? ' × ' + shortOf(e.coHost) : '');
  const thumbOf = (e: EventCard) => coverFor(e.cover, 'list') ?? e.video?.poster ?? null;
  // no poster: the club's initial (as the cards), never an empty grey square
  const rowThumb = (e: EventCard) => ({ src: thumbOf(e)?.thumb, alt: '', monogram: by(e).charAt(0) });

  // the lead: the first pick, any kind, as the card reads it
  const lead = $derived.by(() => {
    const c = cards[0];
    if (!c) return null;
    const pic = backOf(c).pic;
    if ('e' in c) {
      const e = c.e;
      return { c, e, pic, eye: cap(when(e)), title: e.title, meta: [by(e), where(e)].filter(Boolean).join(' · '), mono: by(e).charAt(0), room: null, open: (ev: MouseEvent) => sheets.event(e.id, (ev.currentTarget as HTMLElement).parentElement) };
    }
    const x = look(c);
    return { c, e: null, pic, eye: cap([x.lead, x.line].filter(Boolean).join(' · ')), title: x.title, meta: x.by, mono: x.by.charAt(0), room: x.room, open: () => x.open() };
  });
  const leadId = $derived(lead?.e?.id ?? null);
  const acts = (e: EventCard) => e.my?.status === 'going' || e.my?.status === 'hold' || canGo(e);
  const live = $derived(events.filter((e) => e.startsAt <= now && e.id !== leadId).slice(0, 3));
  const ahead = $derived(events.filter((e) => e.startsAt > now && e.id !== leadId).slice(0, 8));

</script>

{#snippet act(e: EventCard)}
  {#if e.my?.status === 'going'}
    <Button variant="primary" size="s" icon="ticket" onclick={() => sheets.ticket(e.id)}>{t('event.ticket')}</Button>
  {:else if e.my?.status === 'hold'}
    <Button variant="primary" size="s" onclick={() => sheets.pay(e.id)}>{t('event.pay', { price: money(e.price ?? 0) })}</Button>
  {:else}
    <Button variant="primary" size="s" loading={goingBusy.has(e.id)} onclick={() => toggleGoing(e.id, () => sheets.pay(e.id))}>{e.price ? e.freeLeft && session.me?.student?.freeFirst ? t('event.goFree') : t('event.goPrice', { price: money(e.price) }) : t('event.go')}</Button>
  {/if}
{/snippet}

{#snippet leadAct()}
  {#if lead?.e}{@render act(lead.e)}
  {:else if lead?.room}{@const room = lead.room}<Button size="s" icon="map" onclick={() => sheets.map(room)}>{room}</Button>{/if}
{/snippet}

{@render head()}
{#if !searching}
  <!-- the organisations' circles lead the screen (owner, Dec 10); my ticket sits under the lead card -->
  {@render circles()}
  <div class="ds t26">
    {#if lead}{@const m = lead}
      <!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
      <div class="heroes lead" class:tix={m.e?.my?.status === 'going'} onclickcapture={() => tap(m.c)}>
        <HeroCard src={m.pic?.url} position={focusPos(m.pic)} eyebrow={m.eye} title={m.title} meta={m.meta} monogram={m.mono}
          onpointerdown={(ev) => { const e = m.e; if (e) touchAhead(ev, () => prefetchEvent(e.id)); }} onclick={m.open}
          action={(m.e && acts(m.e)) || m.room ? leadAct : undefined} />
      </div>
    {/if}

    {#if tickets.length || askSched}
      <div class="mine">
        <ListGroup>
          {#if askSched}
            <ListRow icon="calendar" title={t('sched.cardTitle')} chevron onclick={() => sheets.schedHowTo()} />
          {/if}
          {#if tickets[0]}{@const e = tickets[0]}
            <ListRow thumb={rowThumb(e)} title={e.title} subtitle={cap(when(e))} value={t('event.ticket')} chevron onclick={() => sheets.ticket(e.id)} />
          {/if}
        </ListGroup>
      </div>
    {/if}

    {#if live.length}
      <h2>{t('event.live')}</h2>
      <ListGroup>
        {#each live as e (e.id)}
          <ListRow thumb={rowThumb(e)} title={e.title} subtitle={[by(e), where(e)].filter(Boolean).join(' · ')} chevron onclick={() => sheets.event(e.id)} />
        {/each}
      </ListGroup>
    {/if}

    {#if ahead.length}
      <h2>{t('studio.upcoming')}</h2>
      {#if ahead.length > 2}
        <div class="rail">
          {#each ahead as e (e.id)}{@const pic = coverFor(e.cover, 'card') ?? e.video?.poster ?? null}
            <MediaCard variant="compact" src={pic?.url} position={focusPos(pic)} lazy alt="" title={e.title} meta={cap(when(e))} monogram={by(e).charAt(0)} onclick={() => sheets.event(e.id)} />
          {/each}
        </div>
      {:else}
        <!-- one or two: rows, a rail of one card read as a hole -->
        <ListGroup>
          {#each ahead as e (e.id)}
            <ListRow thumb={rowThumb(e)} title={e.title} subtitle={[cap(when(e)), where(e)].filter(Boolean).join(' · ')} chevron onclick={() => sheets.event(e.id)} />
          {/each}
        </ListGroup>
      {/if}
    {/if}

    {#if tickets.length > 1}
      <h2>{t('list.yours')}</h2>
      <ListGroup>
        {#each tickets.slice(1) as e (e.id)}
          <ListRow thumb={rowThumb(e)} title={e.title} subtitle={cap(when(e))} value={t('event.ticket')} chevron onclick={() => sheets.ticket(e.id)} />
        {/each}
      </ListGroup>
    {/if}
  </div>
{/if}

<style>
  .t26 { color: var(--color-text-1); font: var(--type-body); }
  .mine { margin-top: var(--space-3); }
  h2 { margin: var(--space-8) 0 var(--space-3); font: var(--type-title-2); letter-spacing: var(--tracking-title); color: var(--color-text-1); }
  /* a rail bleeds to the screen's edges and starts at the gutter */
  .rail { display: flex; gap: var(--space-3); margin: 0 calc(-1 * var(--gutter)); padding: 0 var(--gutter); overflow-x: auto; overscroll-behavior-x: contain;
    scroll-snap-type: x proximity; scroll-padding-left: var(--gutter); scrollbar-width: none; }
  .rail::-webkit-scrollbar { display: none; }
  .rail > :global(*) { scroll-snap-align: start; }
</style>
