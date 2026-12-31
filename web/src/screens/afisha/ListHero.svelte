<script lang="ts">
  import type { Snippet } from 'svelte';
  import type { TransitionConfig } from 'svelte/transition';
  import { cubicOut } from 'svelte/easing';
  import MapIcon from '@lucide/svelte/icons/map';
  import QrCode from '@lucide/svelte/icons/qr-code';
  import { calm } from '../../ui/fold';
  import type { EventCard } from '../../lib/api';
  import { prefetchEvent, goingBusy } from '../../lib/state/data.svelte';
  import { toggleGoing } from '../../lib/state/going';
  import { session } from '../../lib/state/session.svelte';
  import { touchAhead } from '../../lib/touch';
  import { sheets } from '../../lib/state/sheets';
  import { t, money } from '../../lib/i18n/index.svelte';
  import { soon, time, multiDay, daySpan } from '../../lib/time';
  import { shortOf } from '../../lib/short';
  import { focusPos } from '../../lib/photo';
  import { cardAt } from '../../lib/hero';
  import EventPlace from '../../ui/EventPlace.svelte';
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import Button from '../../ui/Button.svelte';
  import HeroArt from './HeroArt.svelte';
  import type { Card, createListHero } from './listHero.svelte';

  type Hero = ReturnType<typeof createListHero>;
  let { cards, now, atCard, look, backOf, canGo, tap, seen, status }: {
    cards: Card[]; now: number; atCard: number;
    look: Hero['look']; backOf: Hero['backOf']; canGo: Hero['canGo']; tap: Hero['tap']; seen: Hero['seen'];
    status: Snippet<[EventCard]>;
  } = $props();
  // a new lead fades in on top; the old one stays whole under it as long, then goes (a plain crossfade dipped to the ground)
  const into = (_: Element): TransitionConfig => ({ duration: calm() ? 0 : 420, easing: cubicOut, css: (k) => `opacity: ${k}; z-index: 1` });
  const under = (_: Element): TransitionConfig => ({ duration: calm() ? 0 : 420, css: () => 'z-index: 0' });
  function slid(ev: Event) {
    const el = ev.currentTarget as HTMLElement, a = el.children[0] as HTMLElement, b = el.children[1] as HTMLElement | undefined;
    seen(b ? cardAt(el.scrollLeft, b.offsetLeft - a.offsetLeft) : 0); // one card's step
  }
</script>

<!-- a cover's small copy, never tapped: frosted once under the island's glass (no backdrop filter), plain on a card of the deck -->
{#snippet frost(pic: { thumb: string; focus?: [number, number] | null } | null)}
  {#if pic}<img class="frost" src={pic.thumb} alt="" style:object-position={focusPos(pic)} />{/if}
{/snippet}
{#snippet melt(pic: { thumb: string; focus?: [number, number] | null } | null)}
  {#if pic}<span class="melt">{@render frost(pic)}</span>{/if}
{/snippet}

<!-- one hero card, any kind: the lead's slot (i 0) and the swiped-to ones -->
{#snippet heroCard(c: Card, i: number)}
  <!-- a story card: the picture whole, and at its foot the picture's own colours melted into a calm field that carries
       three levels of words, no box around them (a small caps line: when; the title; a lockup under a hairline: whose
       it is and where, the one action at its end). The same card for every kind -->
  {#if 'e' in c}
    {@const e = c.e}
    {@const mine = e.my?.status === 'going'}
    <!-- the card is a portrait: the organizer's tall framing (the Feed's), not the wide card's, which lost half its width here -->
    {@const art = backOf(c).pic}
    <section class="hero theme-dark" class:tix={mine && i === 0} class:nopic={!art} onclickcapture={() => tap(c)}>
      <button class="hit" onpointerdown={(ev) => touchAhead(ev, () => prefetchEvent(e.id))} onclick={(ev) => sheets.event(e.id, ev.currentTarget.parentElement)} aria-label={e.title}></button>
      <span class="art"><HeroArt pic={art} emoji={e.emoji} color={e.color ?? e.tint} first={i === 0} clean /></span>
      <div class="shade media-rim"></div>
      <span class="hsub">{@render status(e)}</span>
      <div class="words">
        {@render melt(art)}
        <span class="eye ellipsis num">{soon(e.startsAt, now)} · {multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : time(e.startsAt)}</span>
        <b class="hero-tt clamp-2">{e.title}</b>
        <span class="lock">
          <OrgLogo org={e.org} size={36} />
          <span class="who"><b class="ellipsis">{shortOf(e.org)}{#if e.coHost} × {shortOf(e.coHost)}{/if}</b><span class="hero-place"><EventPlace {e} pin /></span></span>
          <!-- under the thumb: my ticket, or the one tap to sign up -->
          {#if mine}
            <span class="acts"><Button onmedia size="s" onclick={() => sheets.ticket(e.id)}>{#snippet icon()}<QrCode size={15} />{/snippet}{t('event.ticket')}</Button></span>
          {:else if e.my?.status === 'hold'}
            <span class="acts"><Button onmedia size="s" onclick={() => sheets.pay(e.id)}>{t('event.pay', { price: money(e.price ?? 0) })}</Button></span>
          {:else if canGo(e)}
            <span class="acts"><Button onmedia size="s" loading={goingBusy.has(e.id)} onclick={() => toggleGoing(e.id, () => sheets.pay(e.id))}>{e.price ? e.freeLeft && session.me?.student?.freeFirst ? t('event.goFree') : t('event.goPrice', { price: money(e.price) }) : t('event.go')}</Button></span>
          {/if}
        </span>
      </div>
    </section>
  {:else}
    {@const v = look(c)}
    <!-- news, a forum post, my next class: the same card, its picture or a 3D mark, the same three levels -->
    <section class="hero theme-dark" class:nopic={!v.item.cover} onclickcapture={() => tap(c)}>
      <button class="hit" onclick={v.open} aria-label={v.title}></button>
      <span class="art"><HeroArt pic={v.item.cover} emoji={v.item.emoji} color={v.color} first={i === 0} clean /></span>
      <div class="shade media-rim"></div>
      <div class="words">
        {@render melt(v.item.cover)}
        <span class="eye ellipsis num">{#if v.lead}{v.lead} · {/if}{v.line}</span>
        <b class="hero-tt clamp-2">{v.title}</b>
        {#if v.by || v.room}{@const room = v.room}
          <span class="lock">
            <span class="who"><b class="ellipsis">{v.by}</b></span>
            {#if room}<span class="acts"><Button onmedia size="s" onclick={() => sheets.map(room)}>{#snippet icon()}<MapIcon size={15} />{/snippet}{room}</Button></span>{/if}
          </span>
        {/if}
      </div>
    </section>
  {/if}
{/snippet}

    <!-- the hero, personal: swipe through up to eight snapped cards; one markup for every kind -->
    <div class="heroes" role="group" aria-label={t('list.heroPicks')} onscroll={slid}>
    {#each cards as c, i (i ? c.key : '')}
      {#if i}{@render heroCard(c, i)}
      {:else}
        <!-- the lead's slot stays put; a new lead fades in over the old in the same cell (no jump, no dip to the ground) -->
        <div class="lead">
          <!-- the deck: the next two cards wait behind the first, their tops showing over it -->
          {#each cards.slice(1, 3) as b (b.key)}{@const k = backOf(b)}
            <span class="back" style:--c={k.color}>{@render frost(k.pic)}</span>
          {/each}
          {#key c.key}<div class="face" in:into out:under>{@render heroCard(c, 0)}</div>{/key}</div>
      {/if}
    {/each}
    </div>
    <!-- the dots' room is there with one card too: a card that joins later moves nothing under it -->
    <div class="dots" aria-hidden="true">{#if cards.length > 1}{#each cards as c, i (c.key)}<i class={{ on: i === atCard }}></i>{/each}{/if}</div>

<style>
  .hit { position: absolute; inset: 0; z-index: 1; border-radius: inherit; }
  /* the hero is the screen's one featured card. It stands out by what is on it (the cover whole, three levels of words),
     never by light: no glow, no halo; a hair of edge, and on the pale ground the plain shadow any card that size throws.
     The card is media, so it is dark in both themes (.theme-dark: white words) */
  .hero { position: relative; isolation: isolate; display: flex; flex-direction: column; justify-content: flex-end; height: var(--hh);
    border-radius: var(--r-xl); background: var(--media); color: var(--text); box-shadow: var(--media-lift); transition: transform var(--t-fast) var(--ease); }
  .hero:has(> .hit:active) { transform: scale(0.985); }
  /* the hero's cards side by side, one in view, snapped; edge to edge so the next one waits just past the gutter. A
     scroller clips, so it leaves room under the cards for their shadow (it reaches 48px under a card) and takes it
     back with its margins */
  /* (the first-day review: at 480 the card was the whole first screen and the list began under the fold: 300 on a
     tall phone, the list's head and first row in view) */
  .heroes { --hh: clamp(260px, 36vh, 320px); display: flex; gap: var(--s-3); overflow-x: auto; overscroll-behavior-x: contain; scroll-snap-type: x mandatory; scrollbar-width: none;
    margin: calc(-1 * var(--s-4)) calc(-1 * var(--gutter)) -48px; padding: var(--s-4) 0 48px var(--gutter); }
  .heroes::-webkit-scrollbar { display: none; }
  .heroes::after { content: ''; flex: 0 0 calc(var(--gutter) - var(--s-3)); } /* the end's gutter (a scroller's end padding is lost in older WebKit) */
  /* 100% here is the scroller's box minus its left padding: the page's width plus one gutter, so a card takes one gutter
     less and snaps to its start inside the gutter (centre snapping pushed it past both edges) */
  .heroes { scroll-padding-inline: var(--gutter); }
  .heroes > .hero, .lead { flex: 0 0 calc(100% - var(--gutter)); min-width: 0; scroll-snap-align: start; scroll-snap-stop: always; } /* min-width: a flex item never shrinks below its content (the one-line meta) unless told: the card grew past the edge */
  /* the lead's slot: one grid cell the old and the new card share while they crossfade, so the row never moves; minmax(0):
     the cell, like the card, never grows to the meta's width */
  .lead { display: grid; grid-template-columns: minmax(0, 1fr); isolation: isolate; }
  /* the deck behind the first card: each next one a step smaller, higher and dimmer; they fit the scroller's own room
     over the cards (--s-4), and leave with the first card on a swipe */
  .back { grid-area: 1 / 1; z-index: -1; position: relative; overflow: hidden; border-radius: var(--r-xl); background: var(--c); pointer-events: none;
    transform-origin: 50% 0; transform: translateY(-7px) scale(0.93); }
  .back + .back { z-index: -2; transform: translateY(-14px) scale(0.86); } /* the third card, farther */
  .back .frost { inset: 0; width: 100%; height: 100%; filter: none; }
  .back::after { content: ''; position: absolute; inset: 0; background: var(--media); opacity: 0.3; }
  .back + .back::after { opacity: 0.55; }
  .face { grid-area: 1 / 1; display: flex; min-width: 0; }
  .face > .hero { flex: 1; min-width: 0; }
  .dots { display: flex; justify-content: center; gap: 6px; height: 6px; margin-top: var(--s-3); }
  .dots i { width: 6px; height: 6px; border-radius: var(--r-full); background: var(--text-3); opacity: 0.45; transition: opacity var(--t-fast) var(--ease); }
  .dots i.on { opacity: 1; }
  .art { position: absolute; inset: 0; overflow: hidden; border-radius: inherit; pointer-events: none; }
  /* the hair of edge is base.css .media-rim; with no cover, the field deeper toward the words */
  .nopic .shade { background: var(--media-shade); } /* a cover melts into its own colours instead (.melt) */
  /* the cover is whole and clean. The words stand on it with no box: under them the cover's own small copy, blurred
     once and dimmed, comes in from clear over the first 72px (a mask, nothing animated), so the picture melts into a
     field of its own colours that holds white words on a bright, a dark and a busy poster alike */
  .words { position: relative; z-index: 2; /* over the card's own tap */ display: flex; flex-direction: column; padding: 84px 18px var(--s-4);
    border-radius: 0 0 var(--r-xl) var(--r-xl); color: var(--text); text-shadow: var(--media-text-shadow); pointer-events: none; }
  .nopic .words { padding-top: var(--s-4); }
  .melt { position: absolute; inset: 0; z-index: -1; overflow: hidden; border-radius: inherit;
    -webkit-mask-image: linear-gradient(transparent, black 72px); mask-image: linear-gradient(transparent, black 72px); }
  .melt::after { content: ''; position: absolute; inset: 0; background: var(--media-shade); }
  /* the copy lies about where the cover does, and runs well past the card on three sides: a blur fades out toward the
     picture's own edge, and that pale edge must stay outside */
  .frost { position: absolute; left: -56px; bottom: -56px; width: calc(100% + 112px); height: calc(var(--hh) + 56px); max-width: none;
    object-fit: cover; filter: var(--media-frost); }
  /* contain: the words take the card's width and never ask for more. Without it a one-line label's full width (nowrap)
     is the card's min-content, and a flex card grows to it: the root of the card past the right edge (PRs 324, 328) */
  .words { min-width: 0; contain: inline-size; }
  .words > * { min-width: 0; }
  /* over media the tags are white on a clear chip (the accent's blue on a blue cover was 2:1) */
  .hsub { position: absolute; z-index: 2; top: 14px; left: 14px; right: 14px; display: flex; align-items: center; gap: 6px; min-width: 0; pointer-events: none; }
  .hsub:not(:has(:global(*))) { display: none; } /* status is a parent-owned snippet; count its descendants across the component boundary */
  .hsub :global(.chip) { flex: none; background: var(--media-pill); color: var(--on-accent); }
  .eye { margin-bottom: 6px; font: var(--type-cap); letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-2); }
  .hero-tt { font: 700 var(--fs-t1)/1.08 var(--font-display); letter-spacing: -0.035em; }
  /* the lockup: whose it is, where, and the one action; a hairline over it instead of a band of blur */
  .lock { display: flex; align-items: center; gap: 10px; min-height: var(--ctl-s); margin-top: var(--s-3); padding-top: var(--s-3); box-shadow: inset 0 0.5px 0 var(--media-line); }
  .who { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; font: 500 var(--fs-sub)/1.25 var(--font-text); color: var(--text-2); }
  .who > b { font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); }
  .hero-place { display: flex; min-width: 0; }
  .hero-place :global(.place) { text-decoration: none; }
  .hero-place :global(button) { pointer-events: auto; } /* the whole card opens the event; the pin says it is a place */
  .acts { position: relative; z-index: 2; flex: none; display: flex; max-width: 56%; margin-left: auto; pointer-events: auto; text-shadow: none; }
  .acts :global(.btn) { min-width: 0; }

  @media (min-width: 800px) {
    .heroes {
      --hh: clamp(290px, 40vh, 350px); display: grid; grid-auto-flow: column; grid-auto-columns: minmax(280px, 1fr);
      margin: 0; padding: 0 0 var(--s-2); scroll-padding-inline: 0; scrollbar-width: thin;
    }
    .heroes::-webkit-scrollbar { display: revert; }
    .heroes:has(> :only-child) { grid-auto-columns: minmax(0, 660px); }
    .heroes::after, .back, .dots { display: none; }
  }
  @media (min-width: 920px) { .heroes { overflow: visible; } }
</style>
