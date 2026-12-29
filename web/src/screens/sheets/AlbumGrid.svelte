<script lang="ts">
  // Every photo of an album at once (an event's, or one place's from the Gallery): the page is named after it, the
  // count a quiet line under the name, "Add photos" where I may, then the photos edge to edge as a mosaic
  // (sheets/PhotoGrid) in the album's own order. A tap opens
  // the viewer at that photo, grown out of its square; closing it shrinks back into the square it is on now (scrolled
  // to it). Telegram's Back goes viewer -> grid -> sheet; the grid's scroll stays where it was (it never leaves the
  // page under the viewer). The list is live (a getter): what the viewer removes or a new upload shows here as it happens.
  import Plus from '@lucide/svelte/icons/plus';
  import Images from '@lucide/svelte/icons/images';
  import type { AlbumPhoto } from '../../lib/api';
  import type { Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import PhotoGrid from './PhotoGrid.svelte';
  import Pane from '../../ui/Pane.svelte';
  import Button from '../../ui/Button.svelte';

  let { overlay, list, onremove, ongone, add, adding = () => 0, title, about }: {
    overlay: Overlay; list: () => AlbumPhoto[]; onremove?: (p: AlbumPhoto) => Promise<AlbumPhoto[] | null>; ongone?: (p: AlbumPhoto) => void;
    add?: () => void; adding?: () => number; title?: string; about?: () => void;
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
  const view = (i: number) => sheets.photos(photos, i, onremove, ongone, cell, true);
</script>

<Pane {overlay} icon={Images} title={title || t('album.title')} capsuleTitle={t('album.title')}>
  <div bind:this={grid}>
    <!-- under the name: how many, and the album's one action (the ink capsule), before the photos -->
    {#if photos.length}<p class="n fs-body faint num">{tn('gallery.photos', photos.length)}</p>{/if}
    {#if add}
      <div class="add"><Button kind="primary" size="m" disabled={adding() > 0} onclick={add}>{#snippet icon()}<Plus size={18} strokeWidth={2.4} />{/snippet}{t('album.addMine')}</Button></div>
    {:else if about}
      <div class="add"><Button kind="secondary" size="s" onclick={about}>{t('event.about')}</Button></div>
    {/if}
    <PhotoGrid {photos} onopen={(p) => p.pending || view(photos.indexOf(p))} />
    {#if adding()}<p class="up fs-sub faint" aria-busy="true">{t('look.uploading')}</p>
    {:else if add && photos.length < 3}
      <div class="few"><b>{t('gallery.few')}</b><span>{t('gallery.fewText')}</span></div>
    {/if}
  </div>
</Pane>

<style>
  .n { margin: calc(-1 * var(--s-3)) var(--s-1) var(--s-4); }
  .add { display: flex; margin: 0 0 var(--s-4); }
  .up { margin: var(--s-3) var(--s-1) 0; }
  /* an album with a photo or two: a quiet card in the app's grouped-list shape says how it fills */
  .few { display: flex; flex-direction: column; gap: var(--s-1); margin-top: var(--s-4); padding: var(--s-4) var(--card-pad); border-radius: var(--r-group);
    background: var(--surface); box-shadow: var(--elev-1); }
  .few b { font: 600 var(--fs-body)/1.3 var(--font-text); letter-spacing: -0.008em; }
  .few span { font: 450 var(--fs-sub)/1.4 var(--font-text); color: var(--text-3); }
</style>
