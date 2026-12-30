<script lang="ts">
  // The Afisha's first screen on the new design system (ds/, DESIGN.md; lib/ux.ts); List.svelte loads it in place of its
  // top row, hero, "Your events" and the timetable card, with the same data and taps: the organisations' circles, the
  // day's cards side by side (the moment's event or my ticket first, then the picks: a forum post, news, a club's
  // event; a swipe pages them, the next one's edge always in view), my other ticket as a row, then what is on now and
  // what comes soon. A card is the screen's one big thing, down to the tab bar: its poster lies on it whole, its words under
  // the picture (three looks to pick from, lib/ux.ts `hero`). A card with no picture is its colour and its 3D mark. No
  // header of its own and no next-class row (owner, Dec 10): the bar above has the search and the places. Everything it
  // shows is the app's own data.
  // shortcut: the days' list under it is List.svelte's as it ships. If this look wins, the list moves onto ds/ too and
  // First.svelte goes.
  import type { Snippet } from 'svelte';
  import type { ChannelFeedPost, ClassItem, EventCard, Media, Post } from '../../lib/api';
  import { joinAsk } from '../../lib/state/join.svelte';
  import { cardAt, type Pick as HeroPick } from '../../lib/hero';
  import { goingBusy, prefetchEvent } from '../../lib/state/data.svelte';
  import { toggleGoing } from '../../lib/state/going';
  import { touchAhead } from '../../lib/touch';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money, placeOf, friendsLine } from '../../lib/i18n/index.svelte';
  import { dayNo, soon, time, multiDay, daySpan } from '../../lib/time';
  import { myFinals } from '../../lib/classes';
  import { onAndroid } from '../../lib/tg';
  import { ui } from '../../lib/state/ui.svelte';
  import { openFinals } from '../../lib/uninet';
  import { coverFor, focusPos, squareFile } from '../../lib/photo';
  import { shortOf } from '../../lib/short';
  import { hero } from '../../lib/ux';
  import { variant } from '../../lib/variant';
  import Badge from '../../ds/Badge.svelte';
  import Cover from '../../ds/Cover.svelte';
  import Button from '../../ds/Button.svelte';
  import HeroCard from '../../ds/HeroCard.svelte';
  import ListGroup from '../../ds/ListGroup.svelte';
  import ListRow from '../../ds/ListRow.svelte';
  import MediaCard from '../../ds/MediaCard.svelte';
  import gqBanner from '../../assets/gpaquest/banner.webp';
  import gqBadge from '../../assets/gpaquest/badge.webp';

  // List.svelte's own shapes
  type Card = HeroPick & ({ e: EventCard } | { p: Post } | { f: ChannelFeedPost } | { cl: ClassItem; b: number; end: number });
  type Look = { item: { cover: Media | null; emoji: string; color: null }; color: string; title: string; lead: string; line: string; by: string; room: string | null; open: () => void };
  type Pic = { url: string; thumb: string; w?: number; h?: number; focus?: [number, number] | null };
  type Props = {
    searching: boolean; cards: Card[]; now: number;
    /** the events ahead or on, soonest first; my week's tickets but the lead's */
    events: EventCard[]; tickets: EventCard[]; askSched: boolean;
    look: (c: Exclude<Card, { e: EventCard }>) => Look; backOf: (c: Card) => { pic: Pic | null; color: string };
    canGo: (e: EventCard) => boolean; tap: (c: Card) => void;
    /** the card in view changed (a show counts for it alone) */
    seen: (i: number) => void; head: Snippet; circles: Snippet;
  };
  let { searching, cards, now, events, tickets, askSched, look, backOf, canGo, tap, seen, head, circles }: Props = $props();

  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1); // a line's first letter ("tomorrow · 18:30" leads its card)
  const when = (e: EventCard) => `${soon(e.startsAt, now)} · ${multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}`;
  const where = (e: EventCard) => (e.place.trim() || e.online ? placeOf(e.place, e.online) : '');
  const by = (e: EventCard) => shortOf(e.org) + (e.coHost ? ' × ' + shortOf(e.coHost) : '');
  const thumbOf = (e: EventCard) => coverFor(e.cover, 'list') ?? e.video?.poster ?? null;
  // no poster: the club's initial (as the cards), never an empty grey square
  const rowThumb = (e: EventCard) => ({ src: thumbOf(e)?.thumb, alt: '', monogram: by(e).charAt(0) });

  // each pick, any kind, as its card reads it
  const views = $derived(cards.map((c) => {
    const back = backOf(c), pic = back.pic;
    if ('e' in c) {
      const e = c.e, mine = e.my?.status === 'going';
      return { c, e, pic, emoji: e.emoji, color: (pic && e.cover?.color) || back.color, long: false, badge: mine ? t('event.youGo') : e.friends.length ? friendsLine(e.friends.map((f) => f.name)) : undefined,
        eye: cap(when(e)), title: e.title, meta: by(e), sub: where(e), face: { name: by(e), src: e.org.logo ?? undefined }, icon: undefined, room: null, read: false,
        // the event's page grows out of the card's picture itself (ui/rise.ts): the card and its words stay where they are.
        // With no picture of its own, out of the card
        open: (ev: MouseEvent) => { const card = (ev.currentTarget as HTMLElement).parentElement; sheets.event(e.id, card?.querySelector('.back img, .top img, .top .emoji') ?? card); } };
    }
    const x = look(c), f = 'f' in c ? c.f : null;
    // a forum post: the person's words are the card, its warmth under them; never whose they are
    return { c, e: null, pic, emoji: x.item.emoji, color: x.color, long: !!f, badge: undefined, eye: cap([x.lead, x.line].filter(Boolean).join(' · ')), title: x.title,
      meta: f ? String(f.hearts + f.reactions.reduce((n, r) => n + r.n, 0)) : x.by, sub: '', face: undefined, icon: f ? 'heart' as const : undefined,
      room: x.room, read: !x.room, open: () => x.open() };
  }));
  const leadId = $derived(views[0]?.e?.id ?? null);
  // GPA Quest, an outside study game, for testers (me.gpaquest): the first card and the first row; absent, nothing of it
  const gq = $derived(!!session.me?.gpaquest);
  const slots = $derived(views.length + +gq);
  let at = $state(0); // the card in view (the dots)
  function slid(ev: Event) {
    const el = ev.currentTarget as HTMLElement, a = el.children[0] as HTMLElement, b = el.children[1] as HTMLElement | undefined;
    const i = b ? cardAt(el.scrollLeft, b.offsetLeft - a.offsetLeft) : 0; // one card's step
    if (i === at) return;
    at = i;
    if (i >= +gq) seen(i - +gq); // `seen` counts the day's picks alone: GPA Quest's card is none of them
  }
  // the row comes back at its start after a search (List.svelte resets its own)
  $effect(() => { if (searching) at = 0; });
  const acts = (e: EventCard) => e.my?.status === 'going' || e.my?.status === 'hold' || canGo(e);
  // my finals, one tap, in their days only (after week 15 to the last exam)
  const finals = $derived(myFinals(now));
  // my ticket's own row only when it is needed: the day before, the day and while it runs. Earlier, "Events" below holds
  // it with the rest (owner, Dec 28: one event stood three times in a row, here, in "Soon" and in "Events")
  const near = $derived(tickets.filter((e) => dayNo(e.startsAt) <= dayNo(now) + 1));
  const more = $derived(events.filter((e) => e.id !== leadId && !near.includes(e)));
  const live = $derived(more.filter((e) => e.startsAt <= now).slice(0, 3));
  // "Soon" in two looks (lib/variant.ts `soon`): `clean` the poster untouched with its words under it (a poster has its
  // own lettering: a title laid over it read as noise), `poster` the words on the poster's scrim
  const soonLook = variant('soon');
  const ahead = $derived(more.filter((e) => e.startsAt > now).slice(0, 8));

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

{@render head()}
{#if !searching}
  <!-- the organisations' circles lead the screen (owner, Dec 10); my ticket sits under the lead card -->
  {@render circles()}
  <div class="ds t26">
    <!-- the Google Play banner, once this launch did something useful: its own chunk decides the rest (lib/play.ts) -->
    {#if ui.acted && onAndroid}{#await import('./PlayBanner.svelte') then m}<m.default />{/await}{/if}
    <!-- an ask to come into the app's Telegram channel or group, look A: its own chunk, only when one is due (lib/state/join.svelte.ts) -->
    {#if joinAsk.look === 'a' && joinAsk.ask}{#await import('../join/JoinCard.svelte') then m}<m.default kind={joinAsk.ask} />{/await}{/if}
    {#if slots}
      <div class="heroes" role="group" aria-label={t('list.heroPicks')} onscroll={slid}>
        {#if gq}
          <div class="slot">
            <HeroCard look={hero} src={gqBanner} shape={1000 / 562} eyebrow={t('gq.eyebrow')} title={t('gq.title')}
              meta={t('gq.name')} sub={t('gq.kind')} face={{ name: t('gq.name'), src: gqBadge }} onclick={() => sheets.gpaQuest()} />
          </div>
        {/if}
        {#each views as m, i (m.c.key)}
          {#snippet action()}
            {#if m.e}{@render act(m.e)}
            {:else if m.room}{@const room = m.room}<Button size="s" icon="map" onclick={() => sheets.map(room)}>{room}</Button>
            {:else}<Button variant="primary" size="s" onclick={m.open}>{t('list.read')}</Button>{/if}
          {/snippet}
          <!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
          <div class="slot" class:tix={m.e?.my?.status === 'going'} onclickcapture={() => tap(m.c)}>
            <HeroCard look={hero} src={m.pic?.url} thumb={m.pic?.thumb} shape={m.pic?.w && m.pic.h ? m.pic.w / m.pic.h : undefined} position={focusPos(m.pic)} lazy={i + +gq > 0} emoji={m.emoji} color={m.color} badge={m.badge} eyebrow={m.eye} title={m.title}
              long={m.long} meta={m.meta} sub={m.sub} face={m.face} icon={m.icon}
              onpointerdown={(ev) => { const e = m.e; if (e) touchAhead(ev, () => prefetchEvent(e.id)); }} onclick={m.open}
              action={m.e ? (acts(m.e) ? action : undefined) : action} />
          </div>
        {/each}
      </div>
      <!-- the dots' room is there with one card too: a card that joins later moves nothing under it -->
      <div class="dots" aria-hidden="true">{#if slots > 1}{#each { length: slots } as _, i (i)}<i class:on={i === Math.min(at, slots - 1)}></i>{/each}{/if}</div>
    {/if}

    <!-- what is mine under the cards, one group: the timetable asked for until it is in (the one place on this screen
         that asks), my finals in their days, my ticket -->
    {#if near.length || askSched || finals || gq}
      <div class="mine">
        <ListGroup>
          {#if gq}
            <ListRow thumb={{ src: gqBadge, alt: '' }} title={t('gq.name')} subtitle={t('gq.row')} chevron onclick={() => sheets.gpaQuest()}>
              {#snippet trailing()}<Badge label={t('gq.new')} />{/snippet}
            </ListRow>
          {/if}
          {#if askSched}
            <ListRow icon="calendar-plus" title={t('sched.cardTitle')} subtitle={t('sched.howLead')} chevron onclick={() => sheets.schedHowTo()} />
          {/if}
          {#if finals}
            <ListRow icon="graduation" title={t('uni.finals')} chevron onclick={openFinals} />
          {/if}
          {#if near[0]}{@const e = near[0]}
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

    <!-- one or two: none, "Events" right below opens with the same ones -->
    {#if ahead.length > 2}
      <h2>{t('studio.upcoming')}</h2>
      <!-- 160: the card's side (--card-compact-w) -->
      <div class="rail">
        {#each ahead as e (e.id)}{@const pic = coverFor(e.cover, 'card') ?? e.video?.poster ?? null}{@const src = pic ? squareFile(pic, 160) : undefined}
          {#if soonLook === 'clean'}
            <button type="button" class="sc" onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))} onclick={() => sheets.event(e.id)}>
              <span class="pic"><Cover {src} position={focusPos(pic)} lazy alt="" ratio="compact" monogram={by(e).charAt(0)} />
                <span class="when"><Badge variant="on-media" label={cap(soon(e.startsAt, now))} /></span></span>
              <b>{e.title}</b>
              <small>{multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)} · {by(e)}</small>
            </button>
          {:else}
            <MediaCard variant="compact" {src} position={focusPos(pic)} lazy alt="" title={e.title} meta={cap(when(e))} monogram={by(e).charAt(0)} onclick={() => sheets.event(e.id)} />
          {/if}
        {/each}
      </div>
    {/if}

    {#if near.length > 1}
      <h2>{t('list.yours')}</h2>
      <ListGroup>
        {#each near.slice(1) as e (e.id)}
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
  .rail::-webkit-scrollbar, .heroes::-webkit-scrollbar { display: none; }
  /* the day's cards: one in view, snapped (the browser's own, no script). Every card is the page's width, alone or not, so
     the first one's box never depends on how many there are; the next one's edge shows in the gutter: the reason to swipe */
  .heroes { display: flex; gap: var(--space-2); margin: 0 calc(-1 * var(--gutter)); padding: 0 var(--gutter); overflow-x: auto; overscroll-behavior-x: contain;
    scroll-snap-type: x mandatory; scroll-padding-inline: var(--gutter); scrollbar-width: none; }
  /* min-width: a flex item never shrinks below its one-line words unless told */
  .slot { flex: 0 0 100%; min-width: 0; display: flex; scroll-snap-align: start; scroll-snap-stop: always; }
  /* the row is as tall as its first card, the main event's (its poster gives the height); the next ones fill it and
     never stretch it: their own height counts for nothing (their width is the flex basis above) */
  .slot + .slot { contain: size; }
  .slot + .slot :global(.hc) { aspect-ratio: auto; max-height: none; }
  .heroes:has(.slot + .slot)::after { content: ''; flex: 0 0 var(--space-2); } /* the end's gutter (a scroller's end padding is lost in older WebKit) */
  .dots { display: flex; justify-content: center; gap: var(--space-2); height: var(--space-2); margin-top: var(--space-3); }
  .dots i { width: var(--space-2); height: var(--space-2); border-radius: var(--radius-full); background: var(--color-fill-2); transition: background var(--dur-fast) var(--ease-out); }
  .dots i.on { background: var(--color-text-1); }
  /* a computer's window: the cards side by side at a phone's width; up to three share the whole row, and need no dots;
     more scroll, going out softly at the page's edge */
  @media (min-width: 640px) {
    .slot { flex: 1 0 calc(var(--card-compact-w) * 2.25); }
    .slot:only-child { flex-grow: 0; }
  }
  @media (min-width: 1024px) {
    .slot { flex-basis: calc((100% - 2 * var(--space-2)) / 3); }
    .heroes:has(.slot + .slot)::after, .heroes:not(:has(.slot:nth-child(4))) + .dots { display: none; }
    .heroes:has(.slot:nth-child(4)) { --go: linear-gradient(90deg, transparent, var(--text) var(--gutter) calc(100% - var(--gutter)), transparent); -webkit-mask-image: var(--go); mask-image: var(--go); }
  }
  .rail > :global(*) { scroll-snap-align: start; }
  /* a "Soon" card, clean: the poster whole in its square, how soon on it, the words under it on the ground */
  .sc { flex: none; display: flex; flex-direction: column; width: var(--card-compact-w); padding: 0; border: 0; background: none; color: inherit; text-align: left; cursor: pointer;
    -webkit-tap-highlight-color: transparent; transition: transform var(--dur-instant) var(--ease-standard); }
  .sc:active { transform: scale(var(--press-scale-card)); }
  .pic { position: relative; display: block; }
  .when { position: absolute; top: var(--space-2); left: var(--space-2); display: flex; }
  .sc b { margin-top: var(--space-2); font: var(--type-callout-strong); color: var(--color-text-1); text-wrap: balance;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .sc small { margin-top: var(--space-0-5); font: var(--type-caption); color: var(--color-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
</style>
