<script lang="ts">
  // Every photo of an event's album at once, as in the phone's Photos: the page is named after its event, the count a
  // quiet line under it, then square thumbnails edge to edge (sheets/PhotoGrid) in the album's own order. A tap opens
  // the viewer at that photo, grown out of its square; closing it shrinks back into the square it is on now (scrolled
  // to it). Telegram's Back goes viewer -> grid -> sheet; the grid's scroll stays where it was (it never leaves the
  // page under the viewer). The list is live (a getter): what the viewer removes or a new upload shows here as it happens.
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import Images from '@lucide/svelte/icons/images';
  import type { AlbumPhoto } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import PhotoGrid from './PhotoGrid.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay, list, onremove, ongone, add, adding = () => 0, title }: {
    overlay: Overlay; list: () => AlbumPhoto[]; onremove?: (p: AlbumPhoto) => Promise<AlbumPhoto[] | null>; ongone?: (p: AlbumPhoto) => void;
    add?: () => void; adding?: () => number; title?: string;
  } = $props();

  const photos = $derived(list());
  let grid = $state<HTMLDivElement>();

  // the square a photo lives in: brought into view first, so the viewer closes into a place you can see
  function cell(p: AlbumPhoto): Element | null {
    const el = grid?.querySelector(`[data-id="${p.id}"]`);
    const r = el?.getBoundingClientRect();
    if (r && (r.top < 100 || r.bottom > innerHeight - 40)) el!.scrollIntoView({ block: 'center' }); // not under the capsule
    return el ?? null;
  }
  const view = (i: number) => sheets.photos(photos, i, onremove, ongone, cell);
</script>

<Pane {overlay} icon={Images} title={title || t('album.title')}>
  <div bind:this={grid}>
    {#if photos.length}<p class="n fs-sub faint num">{tn('gallery.photos', photos.length)}</p>{/if}
    <PhotoGrid {photos} onopen={(p) => p.pending || view(photos.indexOf(p))} />
    {#if adding()}<p class="up fs-sub faint" aria-busy="true">{t('look.uploading')}</p>{/if}
  </div>
  {#if add}
    <div class="add"><Button kind="gray" size="l" full disabled={adding() > 0} onclick={add}>{#snippet icon()}<ImagePlus size={18} />{/snippet}{t('album.addMine')}</Button></div>
  {/if}
</Pane>

<style>
  .n { margin: calc(-1 * var(--s-3)) var(--s-1) var(--s-4); }
  .up { margin: var(--s-3) var(--s-1) 0; }
  .add { margin-top: var(--s-4); }
</style>
