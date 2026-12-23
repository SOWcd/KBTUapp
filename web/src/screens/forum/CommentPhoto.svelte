<script lang="ts">
  import { api, type Media } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';

  let { photo, full = false }: { photo: Media; full?: boolean } = $props();
  let src = $state('');
  $effect(() => {
    let stopped = false, objectUrl = '';
    const path = full ? photo.url : photo.thumb;
    src = '';
    if (path.startsWith('/api/forum-comment-photos/')) {
      api.forumCommentPhoto(path).then((url) => {
        if (stopped) URL.revokeObjectURL(url);
        else src = objectUrl = url;
      }).catch(() => {});
    } else src = path;
    return () => { stopped = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  });
</script>

{#if src}
  <img {src} alt={t('fc.photo')} draggable="false" style:aspect-ratio={photo.w && photo.h ? photo.w + '/' + photo.h : undefined} />
{/if}

<style>
  img { display: block; width: min(100%, 240px); max-height: 240px; object-fit: contain; border-radius: var(--r-s); }
</style>
