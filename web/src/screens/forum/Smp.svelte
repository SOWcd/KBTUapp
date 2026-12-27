<script lang="ts">
  // The students' Minecraft server's place in the Forum: its builds, each with its coordinates (one tap copies them
  // for the game), and the talk under them. Not a second forum: the same posts, answers, reactions, masks and rules
  // (Post, Thread, Write), told apart by their topic ('mc') alone. The server keeps them out of the whole feed, so
  // those who do not play never scroll past them; here they are the only ones. One action: show a build.
  import { flushSync, onMount } from 'svelte';
  import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';
  import type { ChannelFeedPost } from '../../lib/api';
  import { BUILD } from '../../lib/build';
  import { fw as t } from '../../lib/i18n/forumb';
  import type { ForumRoad } from '../../lib/stats';
  import { haptic } from '../../lib/tg';
  import { open, type Overlay } from '../../lib/state/ui.svelte';
  import { loadChannel, pages } from '../../lib/state/channel.svelte';
  import { loadOlder } from '../../lib/state/channelActions.svelte';
  import { withTerms } from '../../lib/state/terms';
  import { gate, keyOf } from './shared.svelte';
  import { compose } from './Write.svelte';
  import Post from './Post.svelte';
  import Thread from './Thread.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  const page = $derived(pages.mc);
  // mine on its way stands on top (it is put on the whole feed's list when this one was not here yet)
  const rows = $derived.by(() => {
    if (!page?.posts) return null;
    const have = new Set(page.posts.map((p) => p.id));
    return [...(pages.new.posts ?? []).filter((p) => p.topic === BUILD && !have.has(p.id)), ...page.posts.filter((p) => p.topic === BUILD)];
  });
  onMount(() => { void loadChannel(BUILD).catch(() => {}); });

  let paging = $state(false);
  async function older() {
    if (paging) return;
    paging = true; haptic.tap();
    try { await loadOlder(BUILD); } catch { /* the button stays: another tap asks again */ } finally { paging = false; }
  }
  function thread(post: ChannelFeedPost, road?: ForumRoad) {
    const id = open(Thread, { post, from: null, road }, 'sheet.comments', `forum:${post.id}`);
    if (road) flushSync(); // its field takes the focus in this same tap
    return id;
  }
  function share() { haptic.tap(); withTerms(() => gate(() => compose({ topic: BUILD }))); }
</script>

<Sheet {overlay} title="KBTU SMP" heading="KBTU SMP" icon={Gamepad2} tall footer={action}>
  {#if !rows && page?.failed}
    <EmptyState title={t('common.offline')} onretry={() => loadChannel(BUILD)} />
  {:else if !rows}
    <Skeleton kind="rows" n={4} />
  {:else if !rows.length}
    <EmptyState title={t('forumb.mc.empty')} text={t('forumb.mc.emptyText')} />
  {:else}
    <div class="list">
      {#each rows as p (keyOf(p))}
        <div data-post={p.id}><Post post={p} onopen={(_, road) => thread(p, road)} /></div>
      {/each}
    </div>
    {#if page?.cursor}<div class="more"><Button kind="gray" size="s" loading={paging} onclick={older}>{t('fc.earlier')}</Button></div>{/if}
  {/if}
</Sheet>

{#snippet action()}
  <Button kind="primary" size="l" full onclick={share}>{t('forumb.mc.share')}</Button>
{/snippet}

<style>
  /* the posts lie edge to edge under their own thin lines, as in the feed */
  .list { margin-inline: calc(var(--gap) - var(--gutter)); }
  .more { display: grid; place-items: center; padding: var(--s-4) 0; }
</style>
