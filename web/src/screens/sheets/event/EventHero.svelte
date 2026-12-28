<script lang="ts">
  // The event sheet's header: the picture, then what, when and where. The picture is the horizontal clip, else the
  // vertical one, else the photos swiped sideways, else the cover (none: the club's colour as a mesh with the event's
  // 3D mark). The sheet grows out of the tapped poster with this picture on it (data-rise, ui/rise.ts); a tap on it opens it whole in the viewer.
  // Three looks (lib/ux eventLook): `poster`, the picture whole, in its own shape, with nothing of ours over it (a
  // poster has words of its own, often at its very edge): whose event it is, save and share lead the words under it, on
  // the sheet in the theme's ink; `ticket`, a short picture and a calendar leaf beside the words; `card`, the words on
  // the picture, a card inside the sheet. In these two the organisation, save and share float on the picture. The
  // editor's preview keeps the card.
  import Bookmark from '@lucide/svelte/icons/bookmark';
  import Share from '@lucide/svelte/icons/share';
  import VideoCall from '@lucide/svelte/icons/video';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import MapIcon from '@lucide/svelte/icons/map';
  import Button from '../../../ui/Button.svelte';
  import IconButton from '../../../ui/IconButton.svelte';
  import Poster from '../../../ui/Poster.svelte';
  import { calm } from '../../../ui/fold';
  import Tag from '../../../ui/Tag.svelte';
  import OrgTag from '../../../ui/OrgTag.svelte';
  import TwoGisMark from '../../../ui/TwoGisMark.svelte';
  import HeroArt from '../../afisha/HeroArt.svelte';
  import type { EventCard, EventFull, Id, Media } from '../../../lib/api';
  import { ui } from '../../../lib/state/ui.svelte';
  import { toggleSaved } from '../../../lib/state/going';
  import { t, placeOf } from '../../../lib/i18n/index.svelte';
  import { relDay, time, multiDay, daySpan, endTime, parts, dayMonthShort } from '../../../lib/time';
  import { eventLook } from '../../../lib/ux';
  import { sheets } from '../../../lib/state/sheets';
  import { coverFor, focusPos } from '../../../lib/photo';
  import { shortOf } from '../../../lib/short';
  import { service } from '../../../lib/clubs';
  import { campusPlace } from '../../../lib/campusPlace';
  import { openLink } from '../../../lib/tg';
  import type { eventPlace } from '../../../lib/map';

  // found: where the place leads, our map or 2GIS (null: nowhere, it is words); view: pictures in the photo viewer
  let { id, e, preview, found, view, share }: { id: Id; e: EventCard; preview: boolean;
    found: ReturnType<typeof eventPlace>; view: (list: Media[], i: number) => void; share: () => void } = $props();

  const cancelled = $derived(e.status === 'cancelled');
  const look = $derived(preview ? 'card' : eventLook);
  // every second piece is a hyphenated word ("stand-up"): it stays on one line with the font's own hyphen
  const title = $derived(e.title.split(/(\S*\p{L}-\p{L}\S*)/u));
  let pic = $state(0); // which of the header's photos is on screen
  // the horizontal clip plays only where it costs nothing extra: not on the light look or with less motion, not with Data Saver
  const wv = $derived('wideVideo' in e ? (e as EventFull).wideVideo : null);
  const wide = $derived(wv?.url && !cancelled && !calm()
    && !(navigator as { connection?: { saveData?: boolean } }).connection?.saveData ? wv.url : null);
  // the header's still picture (HeroArt, its own scrim under the words); photos swiped sideways and a clip get the header's shade
  const art = $derived(coverFor(e.cover, 'card') ?? e.video?.poster ?? null);
  const strip = $derived(!e.video?.url && !!e.cover && !!e.slides?.length);
  const slides = $derived(strip ? [coverFor(e.cover, 'card')!, ...e.slides] : []);
  const still = $derived(!wide && !strip && !e.video?.url);
  // the picture a tap opens whole (a playing vertical clip keeps its taps; the photos have their own buttons)
  const whole = $derived(still || wide ? e.cover ?? art : null);
  // the poster look's frame is the picture's own shape
  const shape = $derived(wide ? wv?.poster ?? art : e.video?.url ? e.video.poster ?? art : art);
</script>

{#snippet words()}
  <!-- what, when, where: the words on the picture, read in one look; taps fall through to the photos -->
  {@const on = look === 'card' ? 'onphoto' : 'neutral'}
  <div class="slab">
    <div class="tags">
    {#if e.meeting}<Tag tone={on}>{t('event.meeting')}</Tag>{:else if e.visibility === 'members'}<Tag tone={on}>{t('event.teamOnly')}</Tag>{:else if e.visibility === 'leaders'}<Tag tone={on}>{t('event.leaders')}</Tag>{:else if e.firstYear}<Tag tone="warning">{t('event.firstYear')}</Tag>{/if}
    {#if e.school}<Tag tone={on}>{t('event.schoolOnly', { school: shortOf(e.org) })}</Tag>{/if}
    {#if look !== 'poster' && service(e.org)}<Tag tone={on}>{t('clubs.office')}</Tag>{/if}</div>
    <h2 class="ttl">{#each title as w, i (i)}{#if i % 2}<span class="one">{w}</span>{:else}{w}{/if}{/each}</h2>
    {#if cancelled}<p class="cancel">{t('event.cancelledLong')}</p>{/if}
    <p class="when">{multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : relDay(e.startsAt)}, {time(e.startsAt)}{endTime(e.startsAt, e.endsAt) ? ' – ' + endTime(e.startsAt, e.endsAt) : ''}</p>
    <!-- the place, said once: where it leads somewhere it is the way there, the pill a class's room has -->
    {#if found}
      {@const f = found}
      <span class="where to"><Button kind="secondary" size="s" onclick={() => ('url' in f ? openLink(f.url) : sheets.map(e.place))}>
        {#snippet icon()}{#if 'url' in f}<TwoGisMark size={16} />{:else}<MapIcon size={16} />{/if}{/snippet}
        {e.place.trim() ? placeOf(e.place) : t('event.route')}{#if f.kind === 'room' && !campusPlace(e.place)}{' · '}{f.floor ? t('route.floor', { n: f.floor }) : t('route.basement')}{/if}</Button></span>
    {:else if e.place.trim() || e.online || (!e.santa && !e.placeUrl)}<p class="where">{#if e.online}<VideoCall size={14} strokeWidth={1.75} />{:else if !e.place.trim()}<MapPin size={14} strokeWidth={1.75} />{/if}<span>{placeOf(e.place, e.online)}</span></p>{/if}
    {#if e.guestHost}<p class="where">{t('event.with', { host: e.guestHost })} · {t('event.notKbtu')}</p>{/if}
  </div>
{/snippet}

{#snippet who(flat: boolean)}
  <!-- whose it is (its club a tap away), and the two quiet actions; the bar below keeps the one main action alone -->
  {#if e.coHost}<span class="org"><OrgTag org={e.org} co={e.coHost} plain={flat} onpick={(o) => sheets.club(o)} /></span>
  {:else}<button class="org" onclick={() => sheets.club(e.org.id)}><OrgTag org={e.org} plain={flat} /></button>{/if}
  <span class="acts" class:on={e.saved} inert={preview}>
    <IconButton icon={Bookmark} kind={flat ? 'gray' : 'glass'} size="s" on={e.saved} label={e.saved ? t('event.saved') : t('event.save')} onclick={() => toggleSaved(id)} />
    {#if !ui.pills}<IconButton icon={Share} kind={flat ? 'gray' : 'glass'} size="s" label={t('event.share')} onclick={share} />{/if}</span>
{/snippet}

{#snippet dots()}<span class="dots" aria-hidden="true">{#each slides as p, k (p.id)}<i class:on={k === pic}></i>{/each}</span>{/snippet}

<div class="hero theme-dark" class:l-poster={look === 'poster'} class:l-ticket={look === 'ticket'} class:cancelled class:deep={!still} class:nopic={still && !art} class:pics={strip} class:clip={!wide && !!e.video?.url && !cancelled} style:--ar={shape?.w && shape.h ? `${shape.w} / ${shape.h}` : null} data-rise>
  {#if wide}
    <Poster item={e} big radius={0} />
    <video class="wide" src={wide} poster={wv?.poster?.url} autoplay muted loop playsinline preload="none"></video>
  {:else if strip}
    <div class="strip" onscroll={(s) => (pic = Math.round(s.currentTarget.scrollLeft / s.currentTarget.clientWidth))}>
      {#each slides as p, i (p.id)}
        <button class="pic" aria-label={t('fc.photo')} onclick={() => view(slides, i)}>
          <img draggable="false" src={p.url} alt="" decoding="async" loading={i ? 'lazy' : 'eager'} style:object-position={i ? null : focusPos(p)} /></button>
      {/each}
    </div>
    {#if look !== 'poster'}{@render dots()}{/if}
  {:else if e.video?.url}
    <Poster item={e} big play radius={0} dim={cancelled} />
  {:else}
    <HeroArt pic={art} emoji={e.emoji} color={e.color ?? e.tint} first clean={look !== 'card'} />
  {/if}
  <div class="shade media-rim"></div>
  {#if whole}<button class="see" aria-label={t('fc.photo')} onclick={() => view([whole], 0)}></button>{/if}
  {#if look !== 'poster'}<div class="top">{@render who(false)}</div>{/if}
  {#if look === 'card'}{@render words()}{/if}
</div>
{#if look !== 'card'}
  <div class="under" class:flat={look === 'poster'}>
    {#if look === 'poster'}{#if strip}{@render dots()}{/if}<div class="who">{@render who(true)}</div>{/if}
    {#if look === 'ticket'}<div class="leaf" aria-hidden="true"><span>{dayMonthShort(e.startsAt).replace(/[\d.\s]/g, '')}</span><b>{parts(e.startsAt).d}</b></div>{/if}
    {@render words()}
  </div>
{/if}

<style>
  /* the header is media, dark in both themes (.theme-dark: white words, dark glass). The card look writes on it and
     grows with a long title, never cuts it */
  .hero { --hh: clamp(300px, 44vh, 380px); position: relative; isolation: isolate; display: flex; flex-direction: column; justify-content: flex-end;
    min-height: var(--hh); margin: 4px 0 var(--s-4); padding-top: 60px; /* the words stay clear of the top row */ border-radius: var(--r-xl); overflow: hidden; background: var(--media); color: var(--text); }
  .hero > :global(.poster.poster) { position: absolute; inset: 0; } /* ui/Poster is a box in the flow */
  .hero.cancelled > :global(.poster.poster:not(.dim)) { filter: grayscale(1); opacity: 0.6; } /* HeroArt's cover and mesh, as ui/Poster's own dim */
  /* the 3D mark sits under the top row's buttons at the hero's size: smaller and lower here */
  .hero :global(.mark) { top: 52px; transform-origin: 100% 0; transform: rotate(8deg) scale(0.82); }
  .wide { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .strip { position: absolute; inset: 0; display: flex; overflow-x: auto; scroll-snap-type: x mandatory; overscroll-behavior-x: contain; scrollbar-width: none; }
  .strip::-webkit-scrollbar { display: none; }
  .pic { flex: 0 0 100%; scroll-snap-align: start; scroll-snap-stop: always; }
  .pic img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .see { position: absolute; inset: 0; z-index: 1; } /* the whole picture is the way to the viewer; the top row lies over it */
  .dots { position: absolute; left: 0; right: 0; bottom: 10px; z-index: 3; display: flex; justify-content: center; gap: 5px; pointer-events: none; }
  .dots i { width: 6px; height: 6px; border-radius: var(--r-full); background: rgba(255, 255, 255, 0.5); box-shadow: 0 0 4px rgba(0, 0, 0, 0.4); transition: transform var(--t-fast); }
  .dots i.on { background: var(--on-accent); transform: scale(1.25); }
  /* the hair rim; under the card look's words a cover has HeroArt's own scrim, the mesh a lighter one, photos and a clip the scrim */
  .nopic .shade { background: var(--media-shade); }
  .deep .shade { background: var(--media-scrim); }
  .top { position: absolute; z-index: 3; left: 12px; right: 12px; top: 12px; display: flex; align-items: center; justify-content: space-between; gap: 8px; pointer-events: none; } /* a long name yields to the buttons, never under them */
  .top > * { pointer-events: auto; }
  .org { flex: 0 1 auto; min-width: 0; display: flex; }
  .org :global(.tag) { max-width: 100%; min-width: 0; }
  .acts { flex: none; display: flex; gap: 8px; }
  .acts.on :global(.ib:first-child svg) { fill: currentColor; color: var(--warning); }

  /* the words come through a snippet: a rule that reaches them from the header names them :global */
  /* the words (the Afisha hero's slab): the title in the display face, the time in white, the place a step quieter */
  .slab { position: relative; z-index: 2; isolation: isolate; display: flex; flex-direction: column; gap: 3px; padding: var(--s-6) 18px var(--s-4); pointer-events: none;
    text-shadow: var(--media-text-shadow); }
  .pics :global(.slab) { padding-bottom: var(--s-6); } /* the photos' dots under the words */
  .clip :global(.slab) { padding-right: 60px; } /* the clip's sound button */
  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--s-2); text-shadow: none; }
  .tags:not(:has(*)) { display: none; }
  .ttl { margin-bottom: var(--s-1); font: 700 var(--fs-t1)/1.08 var(--font-display); letter-spacing: -0.035em; text-wrap: balance; overflow-wrap: break-word; }
  .one { display: inline-block; max-width: 100%; } /* longer than the line, it still breaks at its hyphen */
  .cancel { font: 600 var(--fs-body)/1.35 var(--font-text); color: var(--danger-text); }
  .when { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: -0.012em; }
  .when::first-letter { text-transform: uppercase; }
  .where { min-width: 0; display: flex; align-items: center; gap: 5px; font: 500 var(--fs-body)/1.3 var(--font-text); color: var(--text-2); }
  .where :global(svg) { flex: none; }
  .to { align-self: flex-start; margin-top: var(--s-2); pointer-events: auto; } /* the slab lets taps through to the photos: not this one */
  .to :global(.btn) { max-width: 100%; text-shadow: none; }
  .to :global(.lbl) { white-space: normal; text-align: start; overflow-wrap: anywhere; } /* an address wraps, never cut */

  /* ticket: the picture runs to the sheet's sides and its top edge (Sheet's `bleed`), the grip on it */
  .l-ticket { margin: 0 calc((var(--gutter) - var(--gap, 0px)) * -1) var(--s-4); }
  .l-ticket .top { top: 24px; }
  /* poster: the whole picture, never cropped, as wide as the column; a tall one is narrower, so that a title of two or
     three lines, the time and the place still stand on the first screen above the bar's button: --tall is what the
     screen leaves it (327 px: the grip, the gaps, the words, the place's pill and the button). No picture: a short field with the mark */
  .l-poster { --tall: max(200px, calc(100vh - max(var(--top), 48px) - var(--safe-bottom) - 327px));
    width: min(100%, calc(var(--tall) * var(--ar, 16 / 9))); aspect-ratio: var(--ar, 16 / 9); min-height: 0; margin: 0 auto var(--s-4); padding-top: 0;
    border-radius: var(--r-s); } /* small: a rounder corner cuts the poster's first letters */
  .l-poster .shade { background: none; }
  .l-poster :global(.mark) { top: 34%; height: 52%; transform: translateX(-50%); }
  /* ticket: the picture alone, short; the day on a calendar leaf beside the words, which stand on the sheet */
  .l-ticket { min-height: 0; aspect-ratio: 3 / 2; padding-top: 0; margin-bottom: var(--s-5); }
  .l-ticket :global(.mark) { top: 26%; height: 54%; transform: translateX(-50%); }
  .under { display: flex; align-items: flex-start; gap: 14px; margin: 0 var(--s-1) var(--s-5); }
  .leaf { flex: none; display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 58px; padding: 8px 6px 9px; border-radius: var(--r-m); background: var(--fill); }
  .leaf span { font: var(--type-cap); color: var(--text-2); }
  .leaf b { font: 700 var(--fs-t1)/1 var(--font-display); letter-spacing: -0.03em; font-variant-numeric: tabular-nums; }
  .under :global(.slab) { flex: 1; min-width: 0; padding: 2px 0 0; text-shadow: none; }
  .flat { flex-direction: column; align-items: stretch; gap: var(--s-2); }
  .who { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); }
  .who .org { position: relative; }
  .who button.org::after { content: ''; position: absolute; inset: -10px 0; } /* a 44 px hit area */
  .flat .dots { position: static; }
  .flat .dots i { background: var(--text-3); box-shadow: none; }
  .flat .dots i.on { background: var(--text); }
  @media (max-width: 359px) { .flat :global(.ttl) { font-size: var(--fs-sec); line-height: 1.12; letter-spacing: -0.025em; } }
</style>
