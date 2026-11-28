<script lang="ts">
  import ImagePlus from '@lucide/svelte/icons/image-plus';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import type { AlbumPhoto } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';

  let { photos, canAddPhotos, over, adding, picker = $bindable(), mosaic = $bindable(), allPhotos, viewAlbum, addPhotos }: {
    photos: AlbumPhoto[]; canAddPhotos: boolean; over: boolean; adding: number;
    picker?: HTMLInputElement; mosaic?: HTMLDivElement;
    allPhotos: () => void; viewAlbum: (i: number) => void; addPhotos: (ev: Event) => void;
  } = $props();

  const shown = $derived(photos.length >= 6 ? 6 : photos.length >= 3 ? 3 : photos.length); // whole blocks of the mosaic
</script>

<!-- the guests' album first, right under the header (after the event it's what the sheet is about) -->
<section class="album">
  <!-- engine: Section could take a trailing action (here "Add"); its header in Group's caption size -->
  <div class="al-h">{#if photos.length}<button class="al-all" onclick={allPhotos}><h3 class="fs-t3">{t('album.title')}<span class="n num">{photos.length}</span></h3><ChevronRight size={18} /></button>
    {:else}<h3 class="fs-t3">{t('album.title')}</h3>{/if}
    <!-- after the event the bar's own "Add photos" does it -->
    {#if canAddPhotos && !over}<Button kind="tinted" size="s" disabled={adding > 0} onclick={() => picker?.click()}>{#snippet icon()}<ImagePlus size={16} />{/snippet}{t('album.add')}</Button>{/if}</div>
  {#if shown || adding}
    <div class="mosaic n{Math.min(shown, 3)}" bind:this={mosaic}>
      {#each photos.slice(0, shown) as p, i (p.id)}
        <button class="ph" data-id={p.id} style="background-color:{p.color ?? 'var(--surface-2)'}" aria-label={i === shown - 1 && photos.length > shown ? undefined : t('fc.photo')} onclick={() => (i === shown - 1 && photos.length > shown ? allPhotos() : viewAlbum(i))}>
          <img draggable="false" src={p.thumb} alt="" loading="lazy" decoding="async" />
          {#if i === shown - 1 && photos.length > shown}<span class="more num">+{photos.length - shown}</span>{/if}
        </button>
      {/each}
      {#each { length: adding } as _, i (i)}<span class="ph wait"></span>{/each}
    </div>
  {:else}
    <EmptyState inline text={t('album.empty')} />
  {/if}
  <input type="file" accept="image/*" multiple hidden bind:this={picker} onchange={addPhotos} />
</section>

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
