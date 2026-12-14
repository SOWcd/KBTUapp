<script lang="ts">
  // The Gallery, as the phone's Photos: nothing to choose, one "+". The events' albums as a strip of covers (a tap
  // opens the event with its album over it), then every photo as square tiles edge to edge, sorted by where it was
  // taken: main building, building 2, dorm, off campus, then the ones that say no place (lib/place.ts; the phone names
  // the place from the photo's own EXIF as it is added, no one picks anything). A tap opens the viewer, which says
  // whose it is and of which event. The "+" (GALLERY) opens the phone's picker; my photos land in the grid at once,
  // marked while they upload.
  // Three new looks beside it until the owner picks one (lib/variant.ts `gallery`; the walls are sheets/PhotoGrid). In
  // all three an album's cover is its newest photo, not the event's poster (a poster's words get cut by the frame):
  //   library: the albums as square covers named under them, then one wall of squares, newest first; the places are
  //            chips over it (a tap shows that place alone)
  //   mosaic:  the albums as wide cards of three photos, then every photo in its own shape in rows, place by place
  //   days:    every event and every place is its own rounded block under its name, the freshest first
  import { calm } from '../../ui/fold';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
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
  import { variant } from '../../lib/variant';
  import PhotoGrid from '../sheets/PhotoGrid.svelte';
  import { focusPos } from '../../lib/photo';
  import { dayMonthShort } from '../../lib/time';
  import Pane from '../../ui/Pane.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';

  let { overlay }: { overlay: Overlay } = $props();

  const look = variant('gallery');
  const sites = $derived(bySite(data.gallery));
  // library: the chip chosen; a place whose last photo went away is "all" again
  let place = $state('all');
  const chip = $derived(sites.some((s) => s.key === place) ? place : 'all');
  // days: the feed cut by event (the freshest first, as the feed goes), then the photos of no event place by place;
  // an album none of whose photos are in the feed still has its block, the event's cover in it
  const meta = (at: number | undefined, n: number) => (at ? dayMonthShort(at) + ' · ' : '') + tn('gallery.photos', n);
  const groups = $derived.by(() => {
    if (look !== 'days') return [];
    const by = new Map<string, AlbumPhoto[]>();
    for (const p of [...data.gallery.filter((p) => p.event), ...sites.flatMap((s) => s.photos.filter((p) => !p.event))]) {
      const k = p.event ? `e${p.event.id}` : p.place ?? 'none';
      if (!by.has(k)) by.set(k, []);
      by.get(k)!.push(p);
    }
    const albums = new Map(data.galleryAlbums.map((a) => [`e${a.id}`, a]));
    const out = [...by].map(([key, photos]) => {
      const a = albums.get(key), ev = photos[0].event;
      return { key, photos, id: ev?.id, cover: undefined as GalleryAlbum['cover'] | undefined, title: ev ? a?.title ?? ev.title : t(`gallery.place.${key as Place | 'none'}`), meta: meta(a?.at, photos.length) };
    });
    for (const a of data.galleryAlbums) if (!by.has(`e${a.id}`)) out.unshift({ key: `e${a.id}`, photos: [], id: a.id, cover: a.cover, title: a.title, meta: meta(a.at, a.n) });
    return out;
  });
  // as drawn: the viewer swipes in this order
  const shown = $derived(look === 'library' ? (chip === 'all' ? data.gallery : sites.find((s) => s.key === chip)!.photos)
    : look === 'days' ? groups.flatMap((g) => g.photos) : sites.flatMap((s) => s.photos));
  const named = $derived(sites.some((s) => s.key !== 'none')); // no place anywhere: one grid, no headers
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
  // my photos started: to where the newest landed (its place's own grid)
  let posted = data.galleryPosted;
  $effect(() => {
    if (data.galleryPosted === posted) return;
    posted = data.galleryPosted;
    place = 'all';
    void tick().then(() => feed?.querySelector('.mine.wait')?.scrollIntoView({ block: 'center', behavior: calm() ? 'auto' : 'smooth' }));
  });

  // an album's cover that didn't load: its newest photo here instead, never a blank card
  let broken = $state<Record<number, boolean>>({});
  const cover = (a: GalleryAlbum) => (broken[a.id] ? data.gallery.find((p) => p.event?.id === a.id && !p.pending)?.thumb : a.cover.thumb);
  // the new looks: its newest photos first, the event's cover when none of them is in the feed
  const shots = (a: GalleryAlbum, n: number) => data.gallery.filter((p) => p.event?.id === a.id && !p.pending).slice(0, n);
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
    <div class="grid" aria-busy="true" aria-hidden="true">{#each { length: 9 } as _, i (i)}<div class="c ghost"></div>{/each}</div>
  {:else if data.galleryState === 'failed'}
    <EmptyState onretry={() => loadGallery(true)} />
  {:else}
    <EmptyState icon={Images} title={t('gallery.none')} text={t(data.galleryPost ? 'gallery.first' : 'gallery.note')} />
  {/if}
{/snippet}

<Pane {overlay} icon={Images} title={t('gallery.title')} bare>
  <div class="page">
    {#if look === 'classic'}
      {#if data.galleryAlbums.length}
        <h2 class="fs-t3">{t('gallery.albums')}</h2>
        <div class="shelf hscroll">
          {#each data.galleryAlbums as a (a.id)}
            {@const src = cover(a)}
            <button class="alb" style:background-color={a.cover.color ?? 'var(--surface-2)'} onclick={() => sheets.event(a.id, null, true)}>
              {#if src}<img {src} alt="" loading="lazy" decoding="async" draggable="false" style:object-position={broken[a.id] ? null : focusPos(a.cover)} onerror={() => (broken[a.id] = true)} />{/if}
              <span class="cap"><b>{a.title}</b><em class="num">{a.at ? dayMonthShort(a.at) + ' · ' : ''}{tn('gallery.photos', a.n)}</em></span>
            </button>
          {/each}
        </div>
      {/if}

      <div class="feed" bind:this={feed}>
        {#each sites as site (site.key)}
          {#if named}<h2 class="fs-t3">{t(`gallery.place.${site.key}`)}</h2>{/if}
          <!-- div[role=button], not button: Pane's swipe from the left edge starts anywhere but on a button -->
          <div class="grid">
            {#each site.photos as p, i (p.key ?? p.id)}
              <div class="c" class:wait={p.pending} class:mine={p.key != null} role="button" tabindex="0" aria-label={`${t('fc.photo')} ${i + 1}`} aria-busy={p.pending} data-id={p.id}
                style:background-color={p.color ?? 'var(--surface-2)'} onclick={() => open(p)} onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(p); } }}>
                <img src={p.thumb} alt="" loading="lazy" decoding="async" draggable="false" use:fade />
                {@render again(p)}
              </div>
            {/each}
          </div>
        {:else}
          {@render blank()}
        {/each}
      </div>
    {:else}
      <div class="feed v2" bind:this={feed}>
        {#if look !== 'days' && data.galleryAlbums.length}
          <div class="shelf hscroll v" class:wide={look === 'mosaic'}>
            {#each data.galleryAlbums as a (a.id)}
              {@const pics = shots(a, look === 'mosaic' ? 3 : 1)}
              <button class="al" onclick={() => sheets.event(a.id, null, true)}>
                {#if pics.length === 3}
                  <span class="cv trio">{#each pics as p (p.id)}<img src={p.thumb} alt="" loading="lazy" decoding="async" draggable="false" style:background-color={p.color ?? 'var(--surface-2)'} />{/each}</span>
                {:else}
                  {@const src = pics[0]?.thumb ?? cover(a)}
                  <span class="cv" style:background-color={pics[0]?.color ?? a.cover.color ?? 'var(--surface-2)'}>
                    {#if src}<img {src} alt="" loading="lazy" decoding="async" draggable="false" style:object-position={pics[0] || broken[a.id] ? null : focusPos(a.cover)} onerror={() => (broken[a.id] = true)} />{/if}
                  </span>
                {/if}
                <b class="ellipsis">{a.title}</b><em class="num">{meta(a.at, a.n)}</em>
              </button>
            {/each}
          </div>
        {/if}
        {#if !shown.length && !groups.length}
          {@render blank()}
        {:else if look === 'library'}
          {#if sites.length > 1}
            <div class="chips hscroll" role="tablist">
              {#each [{ key: 'all' }, ...sites] as s (s.key)}
                <button class="chip" class:on={chip === s.key} role="tab" aria-selected={chip === s.key} onclick={() => (place = s.key)}>{s.key === 'all' ? t('common.all') : t(`gallery.place.${s.key as Place | 'none'}`)}</button>
              {/each}
            </div>
          {/if}
          <PhotoGrid photos={shown} look="square" onopen={open} over={again} />
        {:else if look === 'mosaic'}
          {#each sites as site (site.key)}
            <section class="sec">
              {#if named}<h3><b>{t(`gallery.place.${site.key}`)}</b><em class="num">{tn('gallery.photos', site.photos.length)}</em></h3>{/if}
              <PhotoGrid photos={site.photos} look="rows" onopen={open} over={again} first={shown.indexOf(site.photos[0])} />
            </section>
          {/each}
        {:else}
          {#each groups as g (g.key)}
            {@const id = g.id}
            <section class="day">
              {#if id != null}
                <button class="dh" onclick={() => sheets.event(id, null, true)}><span><b>{g.title}</b><em class="num">{g.meta}</em></span><ChevronRight size={18} strokeWidth={2.2} /></button>
              {:else if groups.length > 1}
                <div class="dh"><span><b>{g.title}</b><em class="num">{g.meta}</em></span></div>
              {/if}
              {#if g.photos.length}
                <PhotoGrid photos={g.photos} look="bento" onopen={open} over={again} first={shown.indexOf(g.photos[0])} />
              {:else if g.cover && id != null}
                <button class="lone" style:background-color={g.cover.color ?? 'var(--surface-2)'} aria-label={g.title} onclick={() => sheets.event(id, null, true)}>
                  <img src={g.cover.thumb} alt="" loading="lazy" decoding="async" draggable="false" style:object-position={focusPos(g.cover)} />
                </button>
              {/if}
            </section>
          {/each}
        {/if}
      </div>
    {/if}
    {#if data.galleryPost}
      {#if !ui.pills}<div class="plus" class:ink={look !== 'classic'}><IconButton icon={Plus} label={t('album.addMine')} kind="glass" size="l" onclick={() => picker?.click()} /></div>{/if}
    {:else if shown.length}
      <p class="note fs-sub faint">{t('gallery.note')}</p>
    {/if}
  </div>
</Pane>
<input type="file" accept="image/*" multiple hidden bind:this={picker} onchange={picked} />

<style>
  /* as tall as the page at least, so the "+" rests at the bottom over an empty Gallery too (the pane's own tail under it) */
  .page { display: flex; flex-direction: column; min-height: calc(100% - var(--safe-bottom) - 40px); }
  h2 { margin: var(--s-5) var(--s-1) var(--s-3); }
  h2:first-child { margin-top: 0; }
  .shelf + .feed > h2:first-child, .shelf + .feed > .grid:first-child { margin-top: var(--s-5); }

  /* albums: covers out to the right edge, one and a half in view to say "swipe" */
  .shelf { gap: var(--s-2); margin: 0 calc(-1 * var(--gutter)); padding: 0 var(--gutter); scroll-padding: 0 var(--gutter); }
  .alb { position: relative; flex: none; width: 220px; height: 140px; border-radius: var(--r-l); overflow: hidden; scroll-snap-align: start; text-align: left;
    transition: transform var(--t-fast) var(--ease); }
  .alb:active { transform: scale(0.98); }
  .alb img, .c img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block;
    user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  /* the low shade the caption sits on, and a hairline that holds a pale cover's edge */
  .alb::after { content: ''; position: absolute; inset: 0; pointer-events: none; border-radius: inherit;
    background: linear-gradient(to top, rgba(4, 6, 16, 0.58), rgba(4, 6, 16, 0.26) 36px, transparent 72px); box-shadow: inset 0 0 0 0.5px rgba(255, 255, 255, 0.1); }
  .cap { position: absolute; z-index: 1; left: 0; right: 0; bottom: 0; padding: 0 14px 12px; display: flex; flex-direction: column; gap: 3px; color: white; }
  .cap b { font: 600 var(--fs-body)/1.2 var(--font-text); letter-spacing: -0.008em; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 1; line-clamp: 1; overflow-wrap: anywhere; }
  .cap em { font: 500 var(--fs-cap)/1.2 var(--font-text); font-style: normal; color: rgba(255, 255, 255, 0.78); }

  /* the photos: squares edge to edge, out of the page's gutters, as the phone's grid (AlbumGrid's) */
  /* minmax(0, 1fr): a column never widens for its content, so every cell is the same square (aspect-ratio on .c, the
     img absolute inside it) */
  .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 2px; margin: 0 calc(-1 * var(--gutter)); }
  @media (min-width: 600px) { .grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .c { position: relative; aspect-ratio: 1; overflow: hidden; cursor: pointer; -webkit-tap-highlight-color: transparent;
    content-visibility: auto; contain-intrinsic-size: auto 125px; }
  .c img { opacity: 0; transition: opacity 260ms ease-out; }
  .c img:global(.in) { opacity: 1; }
  .c:active img { opacity: 0.72; transition-duration: 0ms; }
  .c:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }

  /* mine: it arrives (once), and while it uploads a ring turns in its corner, the photo itself at full strength */
  .mine.wait { animation: g-land 320ms var(--ease-spring) backwards; }
  @keyframes g-land { from { opacity: 0; transform: scale(0.86); } }
  .wait::before { content: ''; position: absolute; z-index: 2; top: 8px; right: 8px; width: 16px; height: 16px; border-radius: var(--r-full);
    border: 2px solid rgba(255, 255, 255, 0.36); border-top-color: white; filter: drop-shadow(0 0 3px rgba(4, 6, 16, 0.5)); animation: g-turn 0.9s linear infinite; }
  @keyframes g-turn { to { transform: rotate(360deg); } }
  .again { position: absolute; z-index: 2; inset: 0; display: flex; align-items: center; justify-content: center; gap: var(--s-2); background: rgba(4, 6, 16, 0.42); }
  /* not here yet: the grid's shape, breathing slowly */
  .ghost { background: var(--surface-2); cursor: default; animation: g-wait 1.6s ease-in-out infinite; }
  @keyframes g-wait { 50% { opacity: 0.55; } }

  /* the new looks (lib/variant.ts `gallery`). An album: its cover, its name and day under it, never words on the photo */
  .shelf.v { gap: var(--s-3); margin-bottom: var(--s-6); }
  .al { flex: none; width: 132px; display: flex; flex-direction: column; text-align: left; scroll-snap-align: start; transition: transform var(--t-fast) var(--ease); }
  .al:active { transform: scale(0.98); }
  .cv { position: relative; display: block; width: 100%; aspect-ratio: 1; margin-bottom: var(--s-2); border-radius: var(--r-m); overflow: hidden; }
  .cv::after { content: ''; position: absolute; inset: 0; border-radius: inherit; box-shadow: inset 0 0 0 0.5px var(--line-2); pointer-events: none; }
  .cv img, .lone img { width: 100%; height: 100%; min-width: 0; min-height: 0; object-fit: cover; display: block; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  .cv:not(.trio) img, .lone img { position: absolute; inset: 0; }
  .al b { font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.008em; }
  .al em, .sec h3 em, .dh em { font: 450 var(--fs-sub)/1.3 var(--font-text); font-style: normal; color: var(--text-3); }
  /* mosaic: a wide card, the next one's edge in view; three photos of the album when it has them */
  .wide .al { width: calc(100% - 44px); }
  .wide .cv { aspect-ratio: 16 / 10; border-radius: var(--r-l); margin-bottom: var(--s-3); }
  .wide .al b { font: var(--type-heading); letter-spacing: var(--track-heading); }
  .trio { display: grid; grid-template: 1fr 1fr / 2fr 1fr; gap: 3px; }
  .trio img:first-child { grid-row: 1 / span 2; }
  /* library: the places, one row of chips; the chosen one is ink on the page's own colour */
  .chips { gap: var(--s-2); margin: 0 calc(-1 * var(--gutter)) var(--s-3); padding: 0 var(--gutter); }
  .chip { position: relative; flex: none; height: 34px; padding: 0 14px; border-radius: var(--r-full); font: 600 var(--fs-sub)/1 var(--font-text); color: var(--text-2); background: var(--fill); }
  .chip::after { content: ''; position: absolute; inset: -5px 0; }
  .chip.on { color: var(--bg); background: var(--text); }
  /* mosaic: a place's name is a quiet line over its rows */
  .sec { margin-bottom: var(--s-5); }
  .sec h3 { display: flex; align-items: baseline; justify-content: space-between; gap: var(--s-2); margin: 0 0 var(--s-2); }
  .sec h3 b { font: 600 var(--fs-body)/1.3 var(--font-text); }
  /* days: a block's name and day, the way into the event's album */
  .day { margin-bottom: var(--s-7); }
  .dh { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); width: 100%; margin-bottom: var(--s-3); text-align: left; color: var(--text-3); }
  .dh span { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .dh b { font: var(--type-heading); letter-spacing: var(--track-heading); color: var(--text); overflow-wrap: anywhere; }
  .dh:active { opacity: 0.6; }
  .lone { position: relative; display: block; width: 100%; aspect-ratio: 16 / 9; border-radius: var(--r-l); overflow: hidden; }

  /* the one control: held over the grid at the thumb's corner; at the page's end it rests under the last row */
  .plus { position: sticky; bottom: calc(var(--safe-bottom) + 24px); z-index: var(--z-sticky); align-self: flex-end; margin: auto 0 -16px; padding-top: var(--s-3); }
  .plus :global(.btn) { color: var(--accent-text); box-shadow: var(--elev-4); }
  .plus.ink :global(.btn) { color: var(--text); } /* the new looks: black and white */
  .note { margin-top: var(--s-4); padding: 0 var(--s-4); text-align: center; }
  @media (prefers-reduced-motion: reduce) { .alb, .c img { transition: none; } .mine.wait, .wait::before, .ghost { animation: none; } }
</style>
