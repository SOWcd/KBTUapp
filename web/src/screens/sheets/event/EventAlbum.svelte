<script lang="ts">
  // The guests' album, right under the header (after the event it's what the sheet is about): who came adds photos
  // (several at once, one upload after another); a mosaic of the first. The footer's "Add photos" and "See" call pick()
  // and all(); `open` (the bot's ph_ link) opens the whole album once the details are in.
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Button from '../../../ui/Button.svelte';
  import EmptyState from '../../../ui/EmptyState.svelte';
  import { burst } from '../../../ui/burst';
  import { api, ApiErr, type AlbumPhoto, type EventFull, type Id } from '../../../lib/api';
  import { say } from '../../../lib/state/ui.svelte';
  import { galleryGone, loadGallery } from '../../../lib/state/gallery';
  import { t, tn } from '../../../lib/i18n/index.svelte';
  import { haptic } from '../../../lib/tg';
  import { count } from '../../../lib/stats';
  import { sheets } from '../../../lib/state/sheets';
  import { shrink } from '../../../lib/photoFile';

  let { id, detail, meeting, over, open, adding = $bindable(0), onchange, oops }: { id: Id; detail: EventFull; meeting: boolean; over: boolean;
    open: boolean; adding?: number; onchange: (d: EventFull) => void; oops: () => void } = $props();

  const photos = $derived(detail.photos);
  const shown = $derived(photos.length >= 6 ? 6 : photos.length >= 3 ? 3 : photos.length); // whole blocks of the mosaic
  let picker = $state<HTMLInputElement>();
  async function addPhotos(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, files = [...(el.files ?? [])].slice(0, 10);
    el.value = '';
    let added = 0;
    adding = files.length;
    for (const file of files) {
      try { onchange(await api.addAlbumPhoto(id, await shrink(file))); added++; count('do.photo'); }
      catch (err) {
        haptic.error();
        if (err instanceof ApiErr && err.code === 'forbidden') { say(t('album.full'), 'pleading_face_3d'); break; }
        say(t('ed.photoBad'), 'pleading_face_3d');
      } finally { adding = Math.max(0, adding - 1); }
    }
    adding = 0;
    if (added) { haptic.ok(); burst(); say(tn('album.added', added), 'camera_with_flash_3d'); void loadGallery(); }
  }
  async function removePhoto(p: AlbumPhoto): Promise<AlbumPhoto[] | null> {
    try { const d = await api.removeAlbumPhoto(id, p.id); onchange(d); galleryGone(p); return d.photos; }
    catch { oops(); return null; }
  }
  const hidePhoto = (p: AlbumPhoto) => { galleryGone(p); onchange({ ...detail, photos: detail.photos.filter((x) => x.id !== p.id) }); }; // reported: gone for me
  // a tile opens its photo, grown out of the tile; the header, "+N" and the bar open all of them, a grid
  let mosaic = $state<HTMLDivElement>();
  const viewAlbum = (i = 0) => sheets.photos(photos, i, removePhoto, hidePhoto, (p) => mosaic?.querySelector(`[data-id="${p.id}"]`), true);
  export const all = () => sheets.album(() => photos, removePhoto, hidePhoto, detail.canAddPhotos ? () => picker?.click() : undefined, () => adding, detail.title);
  export const pick = () => picker?.click();
  let opened = false;
  // opened for its album (a cover in the Gallery, the bot's link): the album's push is the one movement. The event's
  // page rose from below under it in the same frames, a second page moving the other way; it comes unseen (base.css
  // .pane-buried, which the album's pane takes off as it leaves) and is there on Back. No pane came (offline): it shows
  $effect(() => {
    if (!open || opened) return;
    opened = true;
    if (!detail.photos.length) return;
    const sheet = mosaic?.closest('.sheet');
    sheet?.classList.add('pane-buried');
    void Promise.resolve(all()).then(() => setTimeout(() => { if (!sheet?.classList.contains('pane-host')) sheet?.classList.remove('pane-buried'); }, 100));
  });
</script>

{#if !meeting && (photos.length || detail.canAddPhotos)}
  <section class="album">
    <!-- engine: Section could take a trailing action (here "Add"); its header in Group's caption size -->
    <div class="al-h">{#if photos.length}<button class="al-all" onclick={all}><h3 class="fs-t3">{t('album.title')}<span class="n num">{photos.length}</span></h3><ChevronRight size={18} /></button>
      {:else}<h3 class="fs-t3">{t('album.title')}</h3>{/if}
      <!-- after the event the bar's own "Add photos" does it -->
      {#if detail.canAddPhotos && !over}<Button kind="tinted" size="s" disabled={adding > 0} onclick={pick}>{#snippet icon()}<ImagePlus size={16} />{/snippet}{t('album.add')}</Button>{/if}</div>
    {#if shown || adding}
      <div class="mosaic n{Math.min(shown, 3)}" bind:this={mosaic}>
        {#each photos.slice(0, shown) as p, i (p.id)}
          {@const more = i === shown - 1 && photos.length > shown}
          <button class="ph" data-id={p.id} style="background-color:{p.color ?? 'var(--surface-2)'}" aria-label={more ? undefined : t('fc.photo')} onclick={() => (more ? all() : viewAlbum(i))}>
            <img draggable="false" src={p.thumb} alt="" loading="lazy" decoding="async" />
            {#if more}<span class="more num">+{photos.length - shown}</span>{/if}
          </button>
        {/each}
        {#each { length: adding } as _, i (i)}<span class="ph wait"></span>{/each}
      </div>
    {:else}
      <EmptyState inline text={t('album.empty')} />
    {/if}
    <input type="file" accept="image/*" multiple hidden bind:this={picker} onchange={addPhotos} />
  </section>
{/if}

<style>
  /* the guests' album: the first photo big, two beside it, three under (whole blocks only) */
  .album { display: flex; flex-direction: column; gap: 10px; }
  .al-h { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); padding: 0 var(--s-1); }
  .al-h .n { margin-left: var(--s-2); font-weight: 450; color: var(--text-3); }
  .al-all { display: flex; align-items: center; gap: 2px; color: var(--text-3); }
  .al-all h3 { color: var(--text); }
  .al-all:active { opacity: 0.6; }
  .mosaic { display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px; border-radius: var(--r-l); overflow: hidden; }
  .mosaic.n1 { grid-template-columns: 1fr; }
  .mosaic.n2 { grid-template-columns: 1fr 1fr; }
  .ph { position: relative; aspect-ratio: 1; overflow: hidden; display: block; background-size: cover; }
  .mosaic.n1 .ph { aspect-ratio: 16 / 10; }
  .mosaic.n3 .ph:first-child { grid-column: span 2; grid-row: span 2; }
  .ph img { width: 100%; height: 100%; object-fit: cover; display: block; animation: ph-in 420ms ease-out backwards; }
  @keyframes ph-in { from { opacity: 0; } }
  .ph:active img { transform: scale(0.97); transition: transform var(--t-fast); }
  .more { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; color: var(--on-accent); background: rgba(8, 10, 20, 0.5);
    font: 700 var(--fs-sec)/1 var(--font-display); }
  .ph.wait { background: var(--surface-2); animation: ph-wait 1.1s ease-in-out infinite; }
  @keyframes ph-wait { 50% { opacity: 0.5; } }
</style>
