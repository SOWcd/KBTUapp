<script lang="ts">
  // The event sheet's header: what, when and where are words on the picture itself (the Afisha hero's language); the
  // picture is the horizontal clip, else the vertical one, else the photos swiped sideways, else the cover (none: the
  // club's colour as a mesh with the event's 3D mark). Save and share float on it. It grows out of the tapped poster.
  import Bookmark from '@lucide/svelte/icons/bookmark';
  import Share from '@lucide/svelte/icons/share';
  import VideoCall from '@lucide/svelte/icons/video';
  import MapPin from '@lucide/svelte/icons/map-pin';
  import MapIcon from '@lucide/svelte/icons/map';
  import { onMount } from 'svelte';
  import { fly } from '../../../ui/fly';
  import IconButton from '../../../ui/IconButton.svelte';
  import Poster from '../../../ui/Poster.svelte';
  import Tag from '../../../ui/Tag.svelte';
  import OrgTag from '../../../ui/OrgTag.svelte';
  import HeroArt from '../../afisha/HeroArt.svelte';
  import type { EventCard, EventFull, Id, Media } from '../../../lib/api';
  import { ui, type Overlay } from '../../../lib/state/ui.svelte';
  import { toggleSaved } from '../../../lib/state/data.svelte';
  import { t, placeOf } from '../../../lib/i18n/index.svelte';
  import { relDay, time, multiDay, daySpan, endTime } from '../../../lib/time';
  import { sheets } from '../../../lib/state/sheets';
  import { coverFor, focusPos } from '../../../lib/photo';
  import { shortOf } from '../../../lib/short';
  import { service } from '../../../lib/clubs';

  // from: the poster that was tapped; ours: the place is on our map (its icon, not the pin); view: pictures in the photo viewer
  let { overlay, id, e, from, preview, ours, view, share }: { overlay: Overlay; id: Id; e: EventCard; from?: Element | null; preview: boolean;
    ours: boolean; view: (list: Media[], i: number) => void; share: () => void } = $props();

  const cancelled = $derived(e.status === 'cancelled');
  let pic = $state(0); // which of the header's photos is on screen
  let hero = $state<HTMLDivElement>();
  let land = () => {};
  onMount(() => { if (from && hero) land = fly(from, hero, coverFor(e.cover, 'card')?.focus); return () => land(); });
  $effect(() => { if (overlay.closing) land(); });
  // the horizontal clip plays only where it costs nothing extra: not on the light look, not with Data Saver
  const wv = $derived('wideVideo' in e ? (e as EventFull).wideVideo : null);
  const wide = $derived(wv?.url && !cancelled && !document.documentElement.classList.contains('lowfx')
    && !(navigator as { connection?: { saveData?: boolean } }).connection?.saveData ? wv.url : null);
  // the header's still picture (HeroArt, its own scrim under the words); photos swiped sideways and a clip get the header's shade
  const art = $derived(coverFor(e.cover, 'card') ?? e.video?.poster ?? null);
  const strip = $derived(!e.video?.url && !!e.cover && !!e.slides?.length);
  const slides = $derived(strip ? [coverFor(e.cover, 'card')!, ...e.slides] : []);
  const still = $derived(!wide && !strip && !e.video?.url);
</script>

<div class="hero theme-dark" class:cancelled class:deep={!still} class:nopic={still && !art} class:pics={strip} class:clip={!wide && !!e.video?.url && !cancelled} bind:this={hero}>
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
    <span class="dots" aria-hidden="true">{#each [e.cover, ...e.slides] as _, k (k)}<i class:on={k === pic}></i>{/each}</span>
  {:else if e.video?.url}
    <Poster item={e} big play radius={0} dim={cancelled} />
  {:else}
    <HeroArt pic={art} emoji={e.emoji} color={e.color ?? e.tint} first />
  {/if}
  <div class="shade media-rim"></div>
  <!-- over the picture, the floating layer: whose it is, and the two quiet actions (save, share) in glass; the bar
       below keeps the one main action alone -->
  <div class="top">{#if e.coHost}<span class="org"><OrgTag org={e.org} co={e.coHost} onpick={(o) => sheets.club(o)} /></span>
  {:else}<button class="org" onclick={() => sheets.club(e.org.id)}><OrgTag org={e.org} /></button>{/if}
  <span class="acts" class:on={e.saved} inert={preview}>
    <IconButton icon={Bookmark} kind="glass" size="s" on={e.saved} label={e.saved ? t('event.saved') : t('event.save')} onclick={() => toggleSaved(id)} />
    {#if !ui.pills}<IconButton icon={Share} kind="glass" size="s" label={t('event.share')} onclick={share} />{/if}</span></div>
  <!-- what, when, where: the words on the picture, read in one look; taps fall through to the photos -->
  <div class="slab">
    <div class="tags">
    {#if e.meeting}<Tag tone="onphoto">{t('event.meeting')}</Tag>{:else if e.visibility === 'members'}<Tag tone="onphoto">{t('event.teamOnly')}</Tag>{:else if e.visibility === 'leaders'}<Tag tone="onphoto">{t('event.leaders')}</Tag>{:else if e.firstYear}<Tag tone="warning">{t('event.firstYear')}</Tag>{/if}
    {#if e.school}<Tag tone="onphoto">{t('event.schoolOnly', { school: shortOf(e.org) })}</Tag>{/if}
    {#if service(e.org)}<Tag tone="onphoto">{t('clubs.office')}</Tag>{/if}</div>
    <h2 class="ttl" class:strike={cancelled}>{e.title.replace(/(\p{L})-(\p{L})/gu, '$1‑$2')}</h2><!-- "stand-up" stays on one line -->
    {#if cancelled}<p class="cancel">{t('event.cancelledLong')}</p>{/if}
    <p class="when">{multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : relDay(e.startsAt)}, {time(e.startsAt)}{endTime(e.startsAt, e.endsAt) ? ' – ' + endTime(e.startsAt, e.endsAt) : ''}</p>
    <!-- words only (the slab takes no taps): the row below is the way there -->
    {#if e.place.trim() || e.online || (!e.santa && !e.placeUrl)}<p class="where">{#if e.online}<VideoCall size={14} strokeWidth={1.75} />{:else if ours}<MapIcon size={14} strokeWidth={1.75} />{:else}<MapPin size={14} strokeWidth={1.75} />{/if}<span>{placeOf(e.place, e.online)}</span></p>{/if}
    {#if e.guestHost}<p class="where">{t('event.with', { host: e.guestHost })} · {t('event.notKbtu')}</p>{/if}
  </div>
</div>

<style>
  /* the header is media, dark in both themes (.theme-dark: white words, dark glass): the picture whole, the words on it.
     It grows with a long title, never cuts it */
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
  .dots { position: absolute; left: 0; right: 0; bottom: 10px; z-index: 3; display: flex; justify-content: center; gap: 5px; pointer-events: none; }
  .dots i { width: 6px; height: 6px; border-radius: var(--r-full); background: rgba(255, 255, 255, 0.5); box-shadow: 0 0 4px rgba(0, 0, 0, 0.4); transition: transform var(--t-fast); }
  .dots i.on { background: var(--on-accent); transform: scale(1.25); }
  /* the hair rim; a cover has HeroArt's own scrim under the words, the mesh a lighter one, photos and a clip a deep one */
  .nopic .shade { background: var(--media-shade); }
  .deep .shade { background: linear-gradient(rgba(0, 0, 0, 0) 30%, rgba(0, 0, 0, 0.82)); }
  .top { position: absolute; z-index: 3; left: 12px; right: 12px; top: 12px; display: flex; align-items: center; justify-content: space-between; gap: 8px; pointer-events: none; } /* a long name yields to the buttons, never under them */
  .top > * { pointer-events: auto; }
  .org { flex: 0 1 auto; min-width: 0; display: flex; }
  .org :global(.tag) { max-width: 100%; min-width: 0; }
  .acts { flex: none; display: flex; gap: 8px; }
  .acts.on :global(.ib:first-child svg) { fill: currentColor; color: var(--warning); }

  /* the words (the Afisha hero's slab): the title in the display face, the time in white, the place a step quieter */
  .slab { position: relative; z-index: 2; isolation: isolate; display: flex; flex-direction: column; gap: 3px; padding: var(--s-6) 18px var(--s-4); pointer-events: none;
    text-shadow: var(--media-text-shadow); }
  .pics .slab { padding-bottom: var(--s-6); } /* the photos' dots under the words */
  .clip .slab { padding-right: 60px; } /* the clip's sound button */
  .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--s-2); text-shadow: none; }
  .tags:not(:has(*)) { display: none; }
  .ttl { margin-bottom: var(--s-1); font: 700 var(--fs-t1)/1.08 var(--font-display); letter-spacing: -0.035em; text-wrap: balance; overflow-wrap: break-word; }
  .strike { text-decoration: line-through; color: var(--text-2); }
  .cancel { font: 600 var(--fs-body)/1.35 var(--font-text); color: var(--danger-text); }
  .when { font: 600 var(--fs-row)/1.25 var(--font-text); letter-spacing: -0.012em; }
  .when::first-letter { text-transform: uppercase; }
  .where { min-width: 0; display: flex; align-items: center; gap: 5px; font: 500 var(--fs-body)/1.3 var(--font-text); color: var(--text-2); }
  .where :global(svg) { flex: none; }
</style>
