<script lang="ts">
  // The Afisha's first screen in three looks for the owner to pick from (lib/ux.ts; List.svelte loads this in place of
  // its top row and hero, with the same cards, taps and counters):
  //   a  the marquee: the lead's cover from the screen's top edge to edge, the search and the map as glass over it,
  //      the words large at its foot; a swipe pages the picks
  //   b  the ticket: today's date, the tools in one capsule, the week as seven days (a tap goes to that day), and the
  //      picks as tickets with a tear-off stub that holds the one action
  //   c  the bento: one bar (the search, the map, "More"), then all three picks at once, the lead tall, two beside it
  // shortcut: three looks in one file; once he picks, the winner moves into List.svelte and this file goes
  import MapIcon from '@lucide/svelte/icons/map';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import Search from '@lucide/svelte/icons/search';
  import type { menuAction } from '../../ui/menu';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import type { Snippet } from 'svelte';
  import type { ChannelFeedPost, ClassItem, EventCard, Media, Post } from '../../lib/api';
  import type { Pick as HeroPick } from '../../lib/hero';
  import { goingBusy, prefetchEvent } from '../../lib/state/data.svelte';
  import { toggleGoing } from '../../lib/state/going';
  import { touchAhead } from '../../lib/touch';
  import { session } from '../../lib/state/session.svelte';
  import { sheets, openMapFrom } from '../../lib/state/sheets';
  import { t, money } from '../../lib/i18n/index.svelte';
  import { OFFSET, parts, soon, time, multiDay, daySpan, weekday, weekdayShort, dayMonth, dayMonthShort } from '../../lib/time';
  import { shortOf } from '../../lib/short';
  import { haptic } from '../../lib/tg';
  import { calm } from '../../ui/fold';
  import EventPlace from '../../ui/EventPlace.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Button from '../../ui/Button.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import HeroArt from './HeroArt.svelte';

  // List.svelte's own shapes
  type Card = HeroPick & ({ e: EventCard } | { p: Post } | { f: ChannelFeedPost } | { cl: ClassItem; b: number; end: number });
  type Look = { item: { cover: Media | null; emoji: string; color: null }; color: string; title: string; lead: string; line: string; by: string; room: string | null; open: () => void };
  type Pic = { url: string; thumb: string; focus?: [number, number] | null };
  type Props = {
    v: 'a' | 'b' | 'c'; q: string; searching: boolean; cards: Card[]; now: number; today: number;
    days: { d: number; items: { key: string; e?: EventCard }[] }[];
    look: (c: Exclude<Card, { e: EventCard }>) => Look; backOf: (c: Card) => { pic: Pic | null; color: string };
    canGo: (e: EventCard) => boolean; tap: (c: Card) => void; seen: (i: number) => void;
    status: Snippet<[EventCard]>; head: Snippet; circles: Snippet;
    map: boolean; find: (e: MouseEvent) => void; more: Pick<NonNullable<ReturnType<typeof menuAction>>, 'label' | 'icon' | 'haspopup' | 'run'> | null;
  };
  let { v, q = $bindable(), searching, cards, now, today, days, look, backOf, canGo, tap, seen, status, head, circles, map, find, more }: Props = $props();

  // one card of any kind, as every look reads it
  type From = Element | null | undefined;
  const picks = $derived(cards.map((c) => {
    const k = backOf(c);
    if ('e' in c) {
      const e = c.e;
      return { c, e, ...k, emoji: e.emoji, eye: `${soon(e.startsAt, now)} · ${multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}`,
        title: e.title, by: shortOf(e.org) + (e.coHost ? ' × ' + shortOf(e.coHost) : ''), room: null, open: (from: From) => sheets.event(e.id, from) };
    }
    const x = look(c);
    return { c, e: null, ...k, emoji: x.item.emoji, eye: [x.lead, x.line].filter(Boolean).join(' · '), title: x.title, by: x.by, room: x.room, open: (_: From) => x.open() };
  }));
  const acts = (e: EventCard) => e.my?.status === 'going' || e.my?.status === 'hold' || canGo(e);

  let at = $state(0); // the card in view (a, b)
  function slid(ev: Event) {
    const el = ev.currentTarget as HTMLElement, a = el.children[0] as HTMLElement, b = el.children[1] as HTMLElement | undefined;
    const i = b ? Math.round(el.scrollLeft / (b.offsetLeft - a.offsetLeft)) : 0;
    if (i !== at) seen((at = i));
  }

  // b: the week from today, each day with its events' dots
  const noon = (d: number) => d * 86400 - OFFSET + 43200;
  const week = $derived(Array.from({ length: 7 }, (_, i) => {
    const d = today + i, items = days.find((x) => x.d === d)?.items ?? [], ev = items.flatMap((x) => (x.e ? [x.e] : []));
    return { d, no: parts(noon(d)).d, wd: weekdayShort(noon(d)), name: `${weekday(noon(d))}, ${dayMonth(noon(d))}`, any: items.length > 0,
      dots: ev.slice(0, 3).map((e) => e.my?.status === 'going') };
  }));
  const day = $derived(weekday(noon(today)));
  function goDay(ev: MouseEvent, d: number) {
    haptic.select();
    // shortcut: a day past the list's first screenfuls isn't built yet and the tap does nothing; build up to it first if this look wins
    (ev.currentTarget as HTMLElement).closest('.scroll')?.querySelector(`.day[data-d="${d}"]`)?.scrollIntoView({ block: 'start', behavior: calm() ? 'auto' : 'smooth' });
  }
  // a: the cover reaches the screen's top edge, so the tab's scroll edge (its fade under the capsule, App.svelte .tab)
  // steps aside while the cover is in view: over a picture the fade read as a hard band
  function bare(node: HTMLElement) {
    const tab = node.closest<HTMLElement>('.tab');
    if (!tab) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) tab.style.setProperty('--edge-mask', 'none'); else tab.style.removeProperty('--edge-mask'); });
    io.observe(node);
    return () => { io.disconnect(); tab.style.removeProperty('--edge-mask'); };
  }
  const openMap = (e: MouseEvent) => { haptic.tap(); openMapFrom(e); };
</script>

<!-- the one action under the thumb: my ticket, the payment, or the one tap to sign up -->
{#snippet act(e: EventCard, onmedia: boolean, full: boolean)}
  {#if e.my?.status === 'going'}
    <Button {onmedia} {full} size="s" onclick={() => sheets.ticket(e.id)}>{#snippet icon()}<QrCode size={15} />{/snippet}{t('event.ticket')}</Button>
  {:else if e.my?.status === 'hold'}
    <Button {onmedia} {full} size="s" onclick={() => sheets.pay(e.id)}>{t('event.pay', { price: money(e.price ?? 0) })}</Button>
  {:else}
    <Button {onmedia} {full} size="s" loading={goingBusy.has(e.id)} onclick={() => toggleGoing(e.id, () => sheets.pay(e.id))}>{e.price ? e.freeLeft && session.me?.student?.freeFirst ? t('event.goFree') : t('event.goPrice', { price: money(e.price) }) : t('event.go')}</Button>
  {/if}
{/snippet}

{#if v === 'a'}
  <div class={['a-top', { over: !searching && picks.length > 0, 'theme-dark': !searching && picks.length > 0 }]}>
    <span class="a-find glass glass-pill"><SearchField bind:value={q} placeholder={t('list.search')} /></span>
    {#if !searching}
      {#if map}<span class="tw" data-map><Button kind="glass" round label={t('map.open')} onclick={openMapFrom}>{#snippet icon()}<MapIcon size={18} />{/snippet}</Button></span>{/if}
      {#if more}<span class="tw" data-more><Button kind="glass" round label={more.label} haspopup={more.haspopup} onclick={more.run}>{#snippet icon()}{#if more?.icon}<more.icon size={18} />{/if}{/snippet}</Button></span>{/if}
    {/if}
  </div>
  {#if !searching && picks.length}
    <div class="heroes a-pager" role="group" aria-label={t('list.heroPicks')} onscroll={slid} {@attach bare}>
      {#each picks as m, i (m.c.key)}
        <section class="a-hero theme-dark" class:tix={m.e?.my?.status === 'going' && i === 0} class:nopic={!m.pic} onclickcapture={() => tap(m.c)}>
          <button class="hit" onpointerdown={(ev) => { const e = m.e; if (e) touchAhead(ev, () => prefetchEvent(e.id)); }} onclick={(ev) => m.open(ev.currentTarget.parentElement)} aria-label={m.title}></button>
          <span class="art"><HeroArt pic={m.pic} emoji={m.emoji} color={m.color} first={i === 0} clean /></span>
          <div class="a-shade"></div>
          <div class="words">
            {#if m.e}<span class="a-st">{@render status(m.e)}</span>{/if}
            <span class="eye ellipsis num">{m.eye}</span>
            <b class="a-tt clamp-2">{m.title}</b>
            {#if m.e}
              <span class="lock">
                <OrgLogo org={m.e.org} size={36} />
                <span class="who"><b class="ellipsis">{m.by}</b><span class="place"><EventPlace e={m.e} pin /></span></span>
                {#if acts(m.e)}<span class="acts">{@render act(m.e, true, false)}</span>{/if}
              </span>
            {:else if m.by || m.room}{@const room = m.room}
              <span class="lock">
                <span class="who"><b class="ellipsis">{m.by}</b></span>
                {#if room}<span class="acts"><Button onmedia size="s" onclick={() => sheets.map(room)}>{#snippet icon()}<MapIcon size={15} />{/snippet}{room}</Button></span>{/if}
              </span>
            {/if}
          </div>
        </section>
      {/each}
    </div>
    {#if picks.length > 1}<div class="bars" aria-hidden="true">{#each picks as m, i (m.c.key)}<i class={{ on: i === at }}></i>{/each}</div>{/if}
  {/if}
  {@render head()}
  {#if !searching}
    {#if !more}<div class="gap"></div>{/if}
    {@render circles()}
  {/if}

{:else if v === 'b'}
  {#if !searching}
    <div class="b-top">
      <span class="b-date ellipsis"><b>{day.charAt(0).toUpperCase() + day.slice(1)}</b> <span>{dayMonthShort(noon(today))}</span></span>
      <span class="group">
        <button class="tb" aria-label={t('list.search')} onclick={find}><Search size={19} /></button>
        {#if map}<span class="tw" data-map><button class="tb" aria-label={t('map.open')} onclick={openMap}><MapIcon size={19} /></button></span>{/if}
        {#if more}<span class="tw" data-more><button class="tb" aria-haspopup={more.haspopup} aria-label={more.label} onclick={more.run}>{#if more.icon}<more.icon size={19} />{/if}</button></span>{/if}
      </span>
    </div>
    <div class="b-week" role="group" aria-label={t('list.title')}>
      {#each week as w (w.d)}
        <button class="b-day" class:on={w.d === today} disabled={!w.any} aria-label={w.name} onclick={(ev) => goDay(ev, w.d)}>
          {w.wd}<b class="num">{w.no}</b>
          <span class="dots">{#each w.dots as mine, i (i)}<i class:mine></i>{/each}</span>
        </button>
      {/each}
    </div>
  {/if}
  {@render head()}
  {#if !searching}
    {@render circles()}
    {#if picks.length}
      <div class="heroes b-rail" role="group" aria-label={t('list.heroPicks')} onscroll={slid}>
        {#each picks as m, i (m.c.key)}
          <section class="b-tk" class:tix={m.e?.my?.status === 'going' && i === 0} onclickcapture={() => tap(m.c)}>
            <button class="hit" onpointerdown={(ev) => { const e = m.e; if (e) touchAhead(ev, () => prefetchEvent(e.id)); }} onclick={(ev) => m.open(ev.currentTarget.parentElement?.querySelector('.poster'))} aria-label={m.title}></button>
            <span class="b-art"><HeroArt pic={m.pic} emoji={m.emoji} color={m.color} first={i === 0} clean /></span>
            <span class="b-tx">
              <span class="eye ellipsis num">{m.eye}</span>
              <b class="b-tt clamp-2">{m.title}</b>
              {#if m.e}
                <span class="b-by"><OrgLogo org={m.e.org} size={18} /><span class="ellipsis">{m.by}</span></span>
                <span class="b-pl"><EventPlace e={m.e} pin /></span>
              {:else if m.by}<span class="b-by"><span class="ellipsis">{m.by}</span></span>{/if}
            </span>
            <!-- the stub: what it costs and where I stand, the one action at its end (else the way in) -->
            <span class="b-stub">
              {#if m.e}
                <span class="b-st"><span class="b-pr num">{m.e.price ? money(m.e.price) : t('list.f.free')}</span>{@render status(m.e)}</span>
                {#if acts(m.e)}<span class="acts">{@render act(m.e, false, false)}</span>{:else}<ChevronRight size={18} />{/if}
              {:else}{@const room = m.room}
                <span class="b-st"></span>
                {#if room}<span class="acts"><Button kind="gray" size="s" onclick={() => sheets.map(room)}>{#snippet icon()}<MapIcon size={15} />{/snippet}{room}</Button></span>{:else}<ChevronRight size={18} />{/if}
              {/if}
            </span>
          </section>
        {/each}
      </div>
    {/if}
  {/if}

{:else}
  <div class="c-bar">
    <span class="c-find"><SearchField bind:value={q} placeholder={t('list.search')} /></span>
    {#if !searching && (map || more)}
      <i class="sep" aria-hidden="true"></i>
      {#if map}<span class="tw" data-map><button class="tb" aria-label={t('map.open')} onclick={openMap}><MapIcon size={19} /></button></span>{/if}
      {#if more}<span class="tw" data-more><button class="tb" aria-haspopup={more.haspopup} aria-label={more.label} onclick={more.run}>{#if more.icon}<more.icon size={19} />{/if}</button></span>{/if}
    {/if}
  </div>
  {@render head()}
  {#if !searching}
    {@render circles()}
    {#if picks.length}
      <div class="heroes c-grid" class:one={picks.length === 1} class:two={picks.length === 2} role="group" aria-label={t('list.heroPicks')}>
        {#each picks as m, i (m.c.key)}
          <section class="c-tile theme-dark" class:big={i === 0} class:tix={m.e?.my?.status === 'going' && i === 0} class:nopic={!m.pic} onclickcapture={() => tap(m.c)}>
            <button class="hit" onpointerdown={(ev) => { const e = m.e; if (e) touchAhead(ev, () => prefetchEvent(e.id)); }} onclick={(ev) => m.open(ev.currentTarget.parentElement?.querySelector('.poster'))} aria-label={m.title}></button>
            <span class="art"><HeroArt pic={m.pic} emoji={m.emoji} color={m.color} first={i === 0} clean /></span>
            <div class="c-shade media-rim"></div>
            {#if i === 0 && m.e}<span class="c-st">{@render status(m.e)}</span>{/if}
            <div class="c-words">
              <span class="eye ellipsis num">{m.eye}</span>
              <b class="c-tt clamp-2">{m.title}</b>
              {#if i === 0}
                {#if m.by}<span class="c-by ellipsis">{m.by}</span>{/if}
                {#if m.e && acts(m.e)}<span class="acts">{@render act(m.e, true, true)}</span>{/if}
              {/if}
            </div>
          </section>
        {/each}
      </div>
    {/if}
  {/if}
{/if}

<style>
  /* shared by the three looks */
  .hit { position: absolute; inset: 0; z-index: 1; border-radius: inherit; }
  .eye { font: var(--type-cap); letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-2); }
  .art { position: absolute; inset: 0; overflow: hidden; border-radius: inherit; pointer-events: none; }
  .acts { position: relative; z-index: 2; flex: none; display: flex; max-width: 56%; margin-left: auto; pointer-events: auto; text-shadow: none; }
  .acts :global(.btn) { min-width: 0; }
  .tw { display: flex; }
  /* a tool inside a capsule: the icon alone, no body of its own (the capsule is the body) */
  .tb { display: grid; place-items: center; width: var(--ctl-m); height: var(--ctl-m); border-radius: 50%; color: var(--text); -webkit-tap-highlight-color: transparent; transition: opacity var(--t-fast); }
  .tb:active { opacity: 0.5; }

  /* a, the marquee. The cover starts at the screen's top edge, under the capsule; only its foot is rounded. The top row
     floats on it as glass (controls over imagery; three small static pieces, nothing under them scrolls on its own) */
  .a-top { display: flex; align-items: center; gap: var(--s-2); margin-bottom: var(--s-4); }
  .a-top.over { position: absolute; z-index: 3; top: var(--page-top); left: var(--gutter); right: var(--gutter); margin: 0; }
  .a-find { flex: 1; min-width: 0; border-radius: var(--r-full); }
  .a-find :global(.search) { background: none; }
  .a-pager { --hh: clamp(380px, 50vh, 460px); display: flex; overflow-x: auto; overscroll-behavior-x: contain; scroll-snap-type: x mandatory; scrollbar-width: none;
    margin: calc(-1 * var(--page-top)) calc(-1 * var(--gutter)) 0; border-radius: 0 0 var(--r-xl) var(--r-xl); }
  .a-pager::-webkit-scrollbar { display: none; }
  .a-hero { position: relative; isolation: isolate; flex: 0 0 100%; min-width: 0; display: flex; flex-direction: column; justify-content: flex-end; height: var(--hh);
    scroll-snap-align: start; scroll-snap-stop: always; background: var(--media); color: var(--text); }
  /* a clean dark gradient under the words and a short veil under the capsule and the glass; never a blurred copy */
  .a-shade { position: absolute; inset: 0; pointer-events: none; background: linear-gradient(var(--tint-veil), transparent 28%), var(--media-scrim); }
  .nopic .a-shade { background: linear-gradient(var(--tint-veil), transparent 28%), var(--media-shade); }
  .a-hero .art :global(.mark) { top: 28%; height: 30%; } /* clear of the top row and of the words */
  .words { position: relative; z-index: 2; display: flex; flex-direction: column; min-width: 0; contain: inline-size; padding: 0 var(--s-5) var(--s-5);
    color: var(--text); text-shadow: var(--media-text-shadow); pointer-events: none; }
  .words > * { min-width: 0; }
  .a-st { display: flex; align-items: center; gap: 6px; margin-bottom: var(--s-3); }
  .a-st:not(:has(*)) { display: none; }
  .a-st :global(.chip), .c-st :global(.chip) { flex: none; background: var(--media-pill); color: var(--on-accent); }
  .a-st :global(.fr), .c-st :global(.fr) { padding: var(--s-1) 10px var(--s-1) var(--s-1); border-radius: var(--r-full); background: var(--media-pill); color: var(--on-accent); }
  .a-tt { margin-top: 6px; font: 700 var(--fs-title)/1.06 var(--font-display); letter-spacing: -0.04em; }
  .lock { display: flex; align-items: center; gap: 10px; min-height: var(--ctl-s); margin-top: var(--s-4); padding-top: var(--s-3); box-shadow: inset 0 0.5px 0 var(--media-line); }
  .who { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; font: 500 var(--fs-sub)/1.25 var(--font-text); color: var(--text-2); }
  .who > b { font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); }
  .place { display: flex; min-width: 0; }
  .place :global(.place) { text-decoration: none; }
  .place :global(button) { pointer-events: auto; }
  .bars { display: flex; justify-content: center; gap: var(--s-1); margin-top: var(--s-3); }
  .bars i { width: 18px; height: 3px; border-radius: var(--r-full); background: var(--text-3); opacity: 0.4; transition: opacity var(--t-fast) var(--ease); }
  .bars i.on { background: var(--text); opacity: 1; }
  .gap { height: var(--s-4); }

  /* b, the ticket. The date in the display voice (the day bold, the date light), the tools as one quiet capsule */
  .b-top { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); margin-bottom: var(--s-3); }
  .b-date { min-width: 0; padding-left: var(--s-1); font: 700 var(--fs-sec)/1.2 var(--font-display); letter-spacing: -0.03em; }
  .b-date span { color: var(--text-3); font-weight: var(--fw-light); }
  .group { flex: none; display: flex; border-radius: var(--r-full); background: var(--fill); }
  /* the week: seven equal days on the ground, today an ink circle, a dot per event (mine in the accent) */
  .b-week { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); margin-bottom: var(--s-4); }
  .b-day { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: var(--s-1) 0; font: var(--type-micro); letter-spacing: 0.06em; text-transform: uppercase;
    color: var(--text-3); -webkit-tap-highlight-color: transparent; }
  .b-day b { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 50%; font: 600 var(--fs-row)/1 var(--font-display); letter-spacing: -0.02em;
    color: var(--text); transition: transform var(--t-fast) var(--ease); }
  .b-day:active:not(:disabled) b { transform: scale(0.92); }
  .b-day:disabled b { color: var(--text-3); }
  .b-day.on { color: var(--text); }
  .b-day.on b { background: var(--text); color: var(--bg); }
  .dots { display: flex; gap: 3px; height: 4px; }
  .dots i { width: 4px; height: 4px; border-radius: 50%; background: var(--text-3); }
  .dots i.mine { background: var(--accent-text); }
  /* the tickets side by side, the next one's edge in view; the scroller keeps room for a card's shadow */
  .b-rail { display: flex; gap: var(--s-4); overflow-x: auto; overscroll-behavior-x: contain; scroll-snap-type: x mandatory; scrollbar-width: none;
    margin: calc(-1 * var(--s-2)) calc(-1 * var(--gutter)); padding: var(--s-2) var(--gutter); scroll-padding-inline: var(--gutter); }
  .b-rail::-webkit-scrollbar { display: none; }
  .b-tk { position: relative; flex: 0 0 calc(100% - 32px); min-width: 0; display: grid; grid-template-columns: 96px minmax(0, 1fr); column-gap: 14px; padding: var(--s-3);
    border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); scroll-snap-align: start; scroll-snap-stop: always; }
  .b-tk:only-child { flex-basis: 100%; }
  .b-art { position: relative; height: 124px; overflow: hidden; border-radius: var(--r-s); pointer-events: none; transition: transform var(--t-fast) var(--ease); }
  .b-tk:has(> .hit:active) .b-art { transform: scale(0.97); }
  .b-art :global(.mark) { top: 16%; height: 68%; }
  .b-tx { min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: var(--s-1); pointer-events: none; }
  .b-tt { font: 700 var(--fs-t3)/1.15 var(--font-display); letter-spacing: -0.03em; }
  .b-by { display: flex; align-items: center; gap: 6px; min-width: 0; margin-top: 2px; font: 500 var(--fs-sub)/1.2 var(--font-text); color: var(--text-2); }
  .b-pl { position: relative; z-index: 2; display: flex; min-width: 0; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .b-pl :global(.place) { text-decoration: none; }
  .b-pl :global(button) { pointer-events: auto; }
  /* the stub under a perforation: a dashed line between two notches cut out of the card's sides (the ground's colour) */
  .b-stub { position: relative; grid-column: 1 / -1; display: flex; align-items: center; gap: var(--s-2); min-height: var(--ctl-s); margin-top: var(--s-3); padding-top: var(--s-3);
    border-top: 1px dashed var(--line-2); color: var(--text-3); }
  .b-stub::before, .b-stub::after { content: ''; position: absolute; top: -6.5px; width: 14px; height: 14px; border-radius: 50%; background: var(--bg); }
  .b-stub::before { left: calc(-1 * var(--s-3) - 7px); }
  .b-stub::after { right: calc(-1 * var(--s-3) - 7px); }
  .b-st { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--s-2); overflow: hidden; pointer-events: none; }
  .b-pr { flex: none; padding-left: var(--s-1); font: 600 var(--fs-body)/1.2 var(--font-text); color: var(--text); }

  /* c, the bento. One bar holds the search and the tools; the picks are tiles of one family, all in view */
  .c-bar { display: flex; align-items: center; margin-bottom: var(--s-4); padding-right: 2px; border-radius: var(--r-full); background: var(--fill); }
  .c-find { flex: 1; min-width: 0; }
  .c-find :global(.search) { background: none; }
  .sep { flex: none; width: 0.5px; height: 22px; background: var(--separator); }
  .c-bar .tb { width: 42px; }
  .c-grid { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); grid-auto-rows: 148px; gap: 10px; }
  .c-grid.one { grid-template-columns: minmax(0, 1fr); grid-auto-rows: 232px; }
  .c-tile { position: relative; isolation: isolate; min-width: 0; display: flex; flex-direction: column; justify-content: flex-end; border-radius: var(--r-l);
    background: var(--media); color: var(--text); box-shadow: var(--media-lift); transition: transform var(--t-fast) var(--ease); }
  .c-tile:has(> .hit:active) { transform: scale(0.98); }
  .c-tile.big, .c-grid.two .c-tile { grid-row: span 2; }
  .c-grid.one .c-tile.big { grid-row: auto; }
  .c-shade { background: var(--media-scrim); }
  .nopic .c-shade { background: var(--media-shade); }
  .big .art :global(.mark) { top: 19%; height: 31%; }
  .c-st { position: absolute; z-index: 2; top: var(--s-3); left: var(--s-3); right: var(--s-3); display: flex; align-items: center; gap: 6px; overflow: hidden; pointer-events: none; }
  .c-words { position: relative; z-index: 2; display: flex; flex-direction: column; gap: var(--s-1); min-width: 0; contain: inline-size; padding: var(--s-3);
    text-shadow: var(--media-text-shadow); pointer-events: none; }
  .c-words > * { min-width: 0; }
  .c-tile .eye { font: var(--type-micro); letter-spacing: 0.06em; }
  .c-tt { font: 600 var(--fs-body)/1.2 var(--font-text); letter-spacing: -0.01em; }
  .big .c-words { padding: 14px; }
  .big .eye { font: var(--type-cap); letter-spacing: 0.06em; }
  .big .c-tt { font: 700 var(--fs-t3)/1.12 var(--font-display); letter-spacing: -0.03em; }
  .c-by { font: 500 var(--fs-sub)/1.25 var(--font-text); color: var(--text-2); }
  .c-tile .acts { max-width: none; margin: var(--s-2) 0 0; }
</style>
