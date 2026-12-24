<script module lang="ts">
  import { api } from '../../lib/api';

  export function pastedImages(event: ClipboardEvent): File[] {
    const files = Array.from(event.clipboardData?.files ?? []).filter((file) => file.type.startsWith('image/'));
    if (files.length) event.preventDefault();
    return files;
  }

  export interface DraftPhoto {
    url: string;
    id?: string;
    progress: number;
    failed?: boolean;
    cancel: () => void;
  }

  export function clearPhoto(photo: DraftPhoto, discard = false) {
    photo.cancel();
    URL.revokeObjectURL(photo.url);
    if (discard && photo.id) void api.discardForumCommentPhoto(photo.id).catch(() => {});
  }
</script>

<script lang="ts">
  import Camera from '@lucide/svelte/icons/camera';
  import Image from '@lucide/svelte/icons/image';
  import Paperclip from '@lucide/svelte/icons/paperclip';
  import X from '@lucide/svelte/icons/x';
  import { t } from '../../lib/i18n/index.svelte';
  import { shrink } from '../../lib/photoFile';
  import { uploadForumCommentPhoto } from '../../lib/api/forumPhoto';
  import IconButton from '../../ui/IconButton.svelte';
  import { menu } from '../../ui/menu';

  const LIMIT = 4;
  let { photos = $bindable([]), controls = false, disabled = false }: {
    photos?: DraftPhoto[]; controls?: boolean; disabled?: boolean;
  } = $props();

  let gallery = $state<HTMLInputElement>(), camera = $state<HTMLInputElement>();
  function pick(event: MouseEvent) {
    menu(event.currentTarget as Element, [
      { label: t('fct.gallery'), icon: Image, onselect: () => gallery?.click() },
      { label: t('fct.camera'), icon: Camera, onselect: () => camera?.click() },
    ], 'end');
  }

  export function add(files: File[]) {
    if (disabled) return;
    for (const file of files.filter((file) => file.type.startsWith('image/')).slice(0, LIMIT - photos.length)) {
      const url = URL.createObjectURL(file);
      const abort = new AbortController();
      photos = [...photos, { url, progress: 0, cancel: () => abort.abort() }];
      const update = (patch: Partial<DraftPhoto>) => { photos = photos.map((p) => p.url === url ? { ...p, ...patch } : p); };
      void shrink(file).then((image) => uploadForumCommentPhoto(image, (progress) => update({ progress }), abort.signal))
        .then(({ id }) => {
          if (abort.signal.aborted || !photos.some((p) => p.url === url)) void api.discardForumCommentPhoto(id).catch(() => {});
          else update({ id });
        })
        .catch(() => { if (!abort.signal.aborted) update({ failed: true }); });
    }
  }

  function choose(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    add(Array.from(input.files ?? []));
    input.value = '';
  }

  function remove(photo: DraftPhoto) {
    photos = photos.filter((p) => p.url !== photo.url);
    clearPhoto(photo, true);
  }
</script>

{#if controls}
  <input type="file" accept="image/*" multiple hidden bind:this={gallery} onchange={choose} aria-label={t('fct.gallery')} />
  <input type="file" accept="image/*" capture="environment" hidden bind:this={camera} onchange={choose} aria-label={t('fct.camera')} />
  <IconButton icon={Paperclip} label={t('fc.addPhoto')} kind="plain" size="s" disabled={disabled || photos.length >= LIMIT} onclick={pick} />
{:else if photos.length}
  <div class="previews">
    {#each photos as p (p.url)}
      <div class="preview">
        <img src={p.url} alt={t('fc.photo')} />
        {#if !p.id && !p.failed}
          <progress value={p.progress < 1 ? p.progress : undefined} max="1" aria-label={t('fc.uploading')}></progress>
        {/if}
        <span class="remove"><IconButton icon={X} label={t('fc.photoOff')} kind="filled" size="s" onclick={() => remove(p)} /></span>
      </div>
    {/each}
  </div>
  {#if photos.some((p) => p.failed)}<span class="error" role="status">{t('fct.photoFailed')}</span>{/if}
{/if}

<style>
  .previews { display: flex; gap: var(--s-2); padding: 0 var(--s-1); }
  .preview { position: relative; width: 64px; height: 64px; flex: 0 1 64px; min-width: 0; }
  .preview img { display: block; width: 100%; height: 100%; object-fit: cover; border-radius: var(--r-s); }
  .remove { position: absolute; top: 0; right: 0; }
  progress { position: absolute; bottom: 3px; left: 4px; width: calc(100% - 8px); height: 5px; accent-color: var(--text); }
  .error { color: var(--danger-text); font: var(--type-sub); }
</style>
