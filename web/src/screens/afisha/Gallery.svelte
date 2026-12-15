<script lang="ts">
  // The Gallery, as the phone's Photos: one "+" and nothing else to learn. The events' albums as a strip of square
  // covers named under them (a tap opens the event with its album over it; the cover is the album's newest photo, a
  // poster's words get cut by the frame), then every photo as one wall of squares edge to edge, newest first
  // (sheets/PhotoGrid). The places (main building, building 2, dorm, off campus: lib/place.ts; the phone names the
  // place from the photo's own EXIF as it is added) are chips over the wall: a tap shows that place alone. A tap on a
  // photo opens the viewer, which says whose it is and of which event. The "+" (GALLERY) opens the phone's picker; my
  // photos land in the wall at once, marked while they upload.
  import { calm } from '../../ui/fold';
  import Images from '@lucide/svelte/icons/images';
  import Plus from '@lucide/svelte/icons/plus';
  import RotateCw from '@lucide/svelte/icons/rotate-cw';
  import X from '@lucide/svelte/icons/x';
  import { onMount, tick } from 'svelte';
  import type { AlbumPhoto, GalleryAlbum } from '../../lib/api';
  import { data, deleteGallery, dropGallery, galleryGone, loadGallery, postGallery, retryGallery } from '../../lib/state/data.svelte';
  import { ui, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { bySite, type Place } from '../../lib/place';
  import PhotoGrid from '../sheets/PhotoGrid.svelte';
  import { focusPos } from '../../lib/photo';
  import { dayMonthShort } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';

  let { overlay }: { overlay: Overlay } = $props();

  const sites = $derived(bySite(data.gallery));
  // the chip chosen; a place whose last photo went away is "all" again
  let place = $state('all');
  const chip = $derived(sites.some((s) => s.key === place) ? place : 'all');
  const meta = (at: number | undefined, n: number) => (at ? dayMonthShort(at) + ' · ' : '') + tn('gallery.photos', n);
  // as drawn: the viewer swipes in this order
  const shown = $derived(chip === 'all' ? data.gallery : sites.find((s) => s.key === chip)!.photos);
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
  const remove = async (p: AlbumPhoto) => ((await deleteGallery(p)) ? shown : null);
  const open = (p: AlbumPhoto) => { if (!p.pending && !p.failed) sheets.photos(shown, shown.indexOf(p), data.galleryPost ? remove : undefined, galleryGone, cell); };
  function fade(img: HTMLImageElement) {
    const on = () => img.classList.add('in');
    if (img.complete && img.naturalWidth) on(); else img.addEventListener('load', on, { once: true });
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
    place = 'all';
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
    <div class="grid" aria-busy="true" aria-hidden="true">{#each { length: 9 } as _, i (i)}<div class="ghost"></div>{/each}</div>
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
        <div class="shelf hscroll">
          {#each data.galleryAlbums as a (a.id)}
            {@const pic = newest(a)}
            {@const src = pic?.thumb ?? (broken[a.id] ? undefined : a.cover.thumb)}
            <button class="al" onclick={() => sheets.event(a.id, null, true)}>
              <span class="cv" style:background-color={pic?.color ?? a.cover.color ?? 'var(--surface-2)'}>
                {#if src}<img {src} alt="" loading="lazy" decoding="async" draggable="false" style:object-position={pic ? null : focusPos(a.cover)} onerror={() => (broken[a.id] = true)} />{/if}
              </span>
              <b class="ellipsis">{a.title}</b><em class="num">{meta(a.at, a.n)}</em>
            </button>
          {/each}
        </div>
      {/if}
      {#if !shown.length}
        {@render blank()}
      {:else}
        {#if sites.length > 1}
          <div class="chips hscroll" role="tablist">
            {#each [{ key: 'all' }, ...sites] as s (s.key)}
              <button class="chip" class:on={chip === s.key} role="tab" aria-selected={chip === s.key} onclick={() => (place = s.key)}>{s.key === 'all' ? t('common.all') : t(`gallery.place.${s.key as Place | 'none'}`)}</button>
            {/each}
          </div>
        {/if}
        <PhotoGrid photos={shown} onopen={open} over={again} />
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

  /* albums: covers out to the right edge, two and a half in view to say "swipe"; the name and day under the cover,
     never words on the photo */
  .shelf { gap: var(--s-3); margin: 0 calc(-1 * var(--gutter)) var(--s-6); padding: 0 var(--gutter); scroll-padding: 0 var(--gutter); }
  .al { flex: none; width: 132px; display: flex; flex-direction: column; text-align: left; scroll-snap-align: start; transition: transform var(--t-fast) var(--ease); }
  .al:active { transform: scale(0.98); }
  .cv { position: relative; display: block; width: 100%; aspect-ratio: 1; margin-bottom: var(--s-2); border-radius: var(--r-m); overflow: hidden; }
  .cv::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 0.5px var(--line-2); pointer-events: none; }
  .cv img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .al b { font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.008em; }
  .al em { font: 450 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-3); }
  /* the places, one row of chips; the chosen one is ink on the page's own colour */
  .chips { gap: var(--s-2); margin: 0 calc(-1 * var(--gutter)) var(--s-3); padding: 0 var(--gutter); }
  .chip { position: relative; flex: none; height: 34px; padding: 0 14px; border-radius: var(--r-full); font: 600 var(--fs-sub)/1 var(--font-text); color: var(--text-2); background: var(--fill); }
  .chip::after { content: ''; position: absolute; inset: -5px 0; }
  .chip.on { color: var(--bg); background: var(--text); }

  /* a failed upload's Retry and Remove, over its tile */
  .again { position: absolute; z-index: 2; inset: 0; display: flex; align-items: center; justify-content: center; gap: var(--s-2); background: rgba(4, 6, 16, 0.42); }
  /* not here yet: the wall's shape, breathing slowly */
  .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  @media (min-width: 600px) { .grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .ghost { aspect-ratio: 1; background: var(--surface-2); animation: g-wait 1.6s ease-in-out infinite; }
  @keyframes g-wait { 50% { opacity: 0.55; } }

  /* the one control: held over the grid at the thumb's corner; at the page's end it rests under the last row */
  .plus { position: sticky; bottom: calc(var(--safe-bottom) + 24px); z-index: var(--z-sticky); align-self: flex-end; margin: auto 0 -16px; padding-top: var(--s-3); }
  .plus :global(.btn) { color: var(--text); box-shadow: var(--elev-4); } /* black and white, as the page */
  .note { margin-top: var(--s-4); padding: 0 var(--s-4); text-align: center; }
  @media (prefers-reduced-motion: reduce) { .al { transition: none; } .ghost { animation: none; } }
</style>
