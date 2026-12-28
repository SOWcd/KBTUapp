<script lang="ts">
  // The Gallery: one "+" and nothing else to learn, three shelves down one page. Events: their albums as tall covers
  // in a row, the name and the day on the cover's own dark foot (a tap opens the album, which leads to its
  // event; the cover is the album's newest photo), the last week's marked "New". Places (main building, building 2, dorm, off
  // campus: lib/place.ts; the phone names the place from the photo's own EXIF as it is added): a tile of its three
  // newest photos each, a tap opens that place's album (sheets/AlbumGrid). All photos: every one by month, newest
  // first, small squares edge to edge (sheets/PhotoGrid). A tap on a photo opens the viewer, which says whose it is and
  // of which event. The "+" (GALLERY) opens the phone's picker; my photos land in the wall at once, marked while they upload.
  import { calm } from '../../ui/fold';
  import Images from '@lucide/svelte/icons/images';
  import Plus from '@lucide/svelte/icons/plus';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import X from '@lucide/svelte/icons/x';
  import { onMount, tick } from 'svelte';
  import type { AlbumPhoto, GalleryAlbum } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { galleryGone, loadGallery } from '../../lib/state/gallery';
  import { deleteGallery, dropGallery, postGallery, retryGallery } from '../../lib/state/galleryPost';
  import { ui, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { bySite, type Place } from '../../lib/place';
  import PhotoGrid from '../sheets/PhotoGrid.svelte';
  import { focusPos } from '../../lib/photo';
  import { dayMonthShort, monthName, nowTs, parts } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Section from '../../ui/Section.svelte';
  import Tag from '../../ui/Tag.svelte';

  let { overlay }: { overlay: Overlay } = $props();

  const sites = $derived(bySite(data.gallery));
  const meta = (at: number | undefined, n: number) => (at ? dayMonthShort(at) + ' · ' : '') + tn('gallery.photos', n);
  const fresh = (a: GalleryAlbum) => nowTs() - a.at < 7 * 86400;
  // as drawn: the viewer swipes in this order
  const shown = $derived(data.gallery);
  // the wall cut in months ("November 2026"), each knowing its first photo's number; a photo with no day stands unnamed
  const months = $derived.by(() => {
    const out: { key: string; name: string; from: number; photos: AlbumPhoto[] }[] = [];
    const runs = new Map<string, number>(); // the feed is in file order, so the same month can occur in separate runs
    shown.forEach((p, i) => {
      const name = p.at ? `${monthName(p.at)} ${parts(p.at).y}` : '';
      const last = out[out.length - 1];
      if (last?.name === name) last.photos.push(p);
      else {
        const n = runs.get(name) ?? 0;
        runs.set(name, n + 1);
        out.push({ key: `${name}:${n}`, name, from: i, photos: [p] });
      }
    });
    return out;
  });
  // the whole feed as it opens, so the viewer swipes across all of it
  onMount(() => void loadGallery(true));
  // no large title here: the capsule says the name from the start (Pane hushes it as it mounts, after this runs once)
  $effect(() => { if (overlay.quiet) overlay.quiet = false; });
  // the "+" is the top-right pill where the corner is ours (Overlay.action); on a phone in Telegram it floats over the grid
  $effect(() => { overlay.action = !ui.pills ? undefined : data.galleryPost ? { icon: Plus, label: t('album.addMine'), run: () => picker?.click() } : null; });

  // the photo's own tile: brought into view first, so the viewer closes into a place you can see
  let feed = $state<HTMLDivElement>();
  function cell(p: AlbumPhoto): Element | null {
    const el = feed?.querySelector(`[data-id="${p.id}"]`);
    const r = el?.getBoundingClientRect();
    if (r && (r.top < 100 || r.bottom > innerHeight - 40)) el!.scrollIntoView({ block: 'center' });
    return el ?? null;
  }
  // deleted: the viewer goes on with what is left of the list it was opened on
  const remover = (left: () => AlbumPhoto[]) => (data.galleryPost ? async (p: AlbumPhoto) => ((await deleteGallery(p)) ? left() : null) : undefined);
  const open = (p: AlbumPhoto) => { if (!p.pending && !p.failed) sheets.photos(shown, shown.indexOf(p), remover(() => shown), galleryGone, cell, true); };
  // a place's album: live, what I add or delete shows there as it happens
  function openPlace(key: Place | 'none') {
    const list = () => sites.find((s) => s.key === key)?.photos ?? [];
    sheets.album(list, remover(list), galleryGone, data.galleryPost ? () => picker?.click() : undefined, undefined, t(`gallery.place.${key}`));
  }

  // an event's album: one push, as a place's. Opened over its event, the event's page rose first and the photos slid
  // over it. The feed is capped: an album not whole in it still opens from its event
  function openEvent(a: GalleryAlbum) {
    const list = () => data.gallery.filter((p) => p.event?.id === a.id && !p.pending);
    if (list().length < a.n) sheets.event(a.id, null, true);
    else sheets.album(list, remover(list), galleryGone, undefined, undefined, a.title, () => sheets.event(a.id));
  }

  let picker = $state<HTMLInputElement>();
  function picked(e: Event) {
    const el = e.currentTarget as HTMLInputElement, files = [...(el.files ?? [])];
    el.value = '';
    if (files.length) void postGallery(files);
  }
  // my photos started: to where the newest landed (the whole wall)
  let posted = data.galleryPosted;
  $effect(() => {
    if (data.galleryPosted === posted) return;
    posted = data.galleryPosted;
    void tick().then(() => feed?.querySelector('.mine.wait')?.scrollIntoView({ block: 'center', behavior: calm() ? 'auto' : 'smooth' }));
  });

  // an album's cover: its newest photo in the feed, else the event's own cover (nothing once that fails to load)
  let broken = $state<Record<number, boolean>>({});
  const newest = (a: GalleryAlbum) => data.gallery.find((p) => p.event?.id === a.id && !p.pending);
</script>

{#snippet again(p: AlbumPhoto)}
  {#if p.failed}
    <span class="again">
      {#if data.galleryPost}<IconButton icon={RotateCw} label={t('common.retry')} kind="glass" size="s" onclick={(e) => { e.stopPropagation(); void retryGallery(p); }} />{/if}
      <IconButton icon={X} label={t('album.remove')} kind="glass" size="s" onclick={(e) => { e.stopPropagation(); dropGallery(p); }} />
    </span>
  {/if}
{/snippet}
{#snippet blank()}
  {#if data.galleryState === 'new'}
    <div class="grid" aria-busy="true" aria-hidden="true">{#each { length: 12 } as _, i (i)}<div class="ghost"></div>{/each}</div>
  {:else if data.galleryState === 'failed'}
    <EmptyState onretry={() => loadGallery(true)} />
  {:else}
    <EmptyState icon={Images} title={t('gallery.none')} text={t(data.galleryPost ? 'gallery.first' : 'gallery.note')} />
  {/if}
{/snippet}

<Pane {overlay} icon={Images} title={t('gallery.title')} bare>
  <div class="page">
    <div class="feed" bind:this={feed}>
      {#if data.galleryAlbums.length}
        <Section title={t('gallery.events')} count={data.galleryAlbums.length}>
          <div class="shelf hscroll">
            {#each data.galleryAlbums as a (a.id)}
              {@const pic = newest(a)}
              {@const src = pic?.thumb ?? (broken[a.id] ? undefined : a.cover.thumb)}
              <button class="al" style:background-color={pic?.color ?? a.cover.color ?? 'var(--surface-2)'} onclick={() => openEvent(a)}>
                {#if src}<img {src} alt="" loading="lazy" decoding="async" draggable="false" style:object-position={pic ? null : focusPos(a.cover)} onerror={() => (broken[a.id] = true)} />{/if}
                {#if fresh(a)}<span class="new"><Tag tone="onphoto">{t('gallery.new')}</Tag></span>{/if}
                <span class="foot"><b>{a.title}</b><em class="num">{meta(a.at, a.n)}</em></span>
              </button>
            {/each}
          </div>
        </Section>
      {/if}
      {#if sites.length > 1}
        <Section title={t('gallery.places')} count={sites.length}>
          <div class="places">
            {#each sites as s (s.key)}
              <button class="pl" onclick={() => openPlace(s.key)}>
                <span class="tile n{Math.min(s.photos.length, 3)}">
                  {#each s.photos.slice(0, 3) as p (p.key ?? p.id)}<img src={p.thumb} alt="" loading="lazy" decoding="async" draggable="false" style:background-color={p.color ?? 'var(--surface-2)'} />{/each}
                </span>
                <b class="ellipsis">{t(`gallery.place.${s.key}`)}</b><em class="num">{tn('gallery.photos', s.photos.length)}</em>
              </button>
            {/each}
          </div>
        </Section>
      {/if}
      {#if !shown.length}
        {@render blank()}
      {:else}
        <Section title={t('gallery.all')} count={shown.length}>
          <div class="wall">
            {#each months as m (m.key)}
              {#if m.name}<h3 class="month">{m.name}</h3>{/if}
              <PhotoGrid wall photos={m.photos} from={m.from} onopen={open} over={again} />
            {/each}
          </div>
        </Section>
      {/if}
    </div>
    {#if data.galleryPost}
      {#if !ui.pills}<div class="plus"><IconButton icon={Plus} label={t('album.addMine')} kind="glass" size="l" onclick={() => picker?.click()} /></div>{/if}
    {:else if shown.length}
      <p class="note fs-sub faint">{t('gallery.note')}</p>
    {/if}
  </div>
</Pane>
<input type="file" accept="image/*" multiple hidden bind:this={picker} onchange={picked} />

<style>
  /* as tall as the page at least, so the "+" rests at the bottom over an empty Gallery too (the pane's own tail under it) */
  .page { display: flex; flex-direction: column; min-height: calc(100% - var(--safe-bottom) - 40px); }

  .feed { display: flex; flex-direction: column; gap: var(--s-8); }
  .al b, .pl b, .al em, .pl em { display: block; font-style: normal; }

  /* events: tall covers out to the right edge, the next one's edge in view to say "swipe". The words stand on the
     cover's own dark foot (the app's media scrim: no box, no blur), white in both themes */
  .shelf { gap: var(--s-3); margin: 0 calc(-1 * var(--gutter)); padding: 0 var(--gutter); scroll-padding: 0 var(--gutter); }
  .al { position: relative; flex: none; width: min(296px, 78vw); aspect-ratio: 37 / 40; border-radius: var(--r-l); overflow: hidden; text-align: left; scroll-snap-align: start;
    transition: transform var(--t-fast) var(--ease); }
  .al:active { transform: scale(0.98); }
  .al:only-child { width: 100%; aspect-ratio: 5 / 4; } /* a lone album: the whole row, nothing to swipe to */
  .al::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 0.5px var(--line-2); pointer-events: none; }
  .al img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .new { position: absolute; top: var(--s-3); left: var(--s-3); }
  .foot { position: absolute; inset: auto 0 0; padding: 96px var(--s-5) var(--s-4); color: white; background: var(--media-scrim); }
  .foot b { font: 700 var(--fs-sec)/1.15 var(--font-display); letter-spacing: -0.025em; overflow-wrap: break-word;
    display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .foot em { margin-top: var(--s-1); font: 450 var(--fs-sub)/1.3 var(--font-text); color: rgba(255, 255, 255, 0.78); }

  /* places: two a row, a tile of the place's three newest (the first large), its name and count under it */
  .places { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-5) var(--s-3); }
  @media (min-width: 600px) { .places { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .pl { min-width: 0; text-align: left; transition: transform var(--t-fast) var(--ease); }
  .pl:active { transform: scale(0.98); }
  .tile { position: relative; display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 2px;
    aspect-ratio: 4 / 3; margin-bottom: var(--s-2); border-radius: var(--r-m); overflow: hidden; }
  .tile::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 0.5px var(--line-2); pointer-events: none; }
  .tile img { width: 100%; height: 100%; object-fit: cover; display: block; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .tile img:first-child, .tile.n2 img { grid-row: span 2; }
  .tile.n1 img { grid-column: 1 / -1; }
  .pl b { padding: 0 2px; font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.008em; }
  .pl em { padding: 0 2px; font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }

  /* all photos: a quiet month over each stretch of the wall */
  .month { margin: var(--s-5) var(--s-1) var(--s-2); font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text-3); }
  .month:first-child { margin-top: 0; }

  /* a failed upload's Retry and Remove, over its tile */
  .again { position: absolute; z-index: 2; inset: 0; display: flex; align-items: center; justify-content: center; gap: var(--s-2); background: rgba(4, 6, 16, 0.42); }
  /* not here yet: the wall's shape, breathing slowly */
  .grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  @media (min-width: 600px) { .grid { grid-template-columns: repeat(6, minmax(0, 1fr)); } }
  .ghost { aspect-ratio: 1; background: var(--surface-2); animation: g-wait 1.6s ease-in-out infinite; }
  @keyframes g-wait { 50% { opacity: 0.55; } }

  /* the one control: held over the grid at the thumb's corner; at the page's end it rests under the last row */
  .plus { position: sticky; bottom: calc(var(--safe-bottom) + 24px); z-index: var(--z-sticky); align-self: flex-end; margin: auto 0 -16px; padding-top: var(--s-3); }
  .plus :global(.btn) { color: var(--text); box-shadow: var(--elev-4); } /* black and white, as the page */
  .note { margin-top: var(--s-4); padding: 0 var(--s-4); text-align: center; }
  @media (prefers-reduced-motion: reduce) { .al, .pl { transition: none; } .ghost { animation: none; } }
</style>
