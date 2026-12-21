<script lang="ts">
  import SmilePlus from '@lucide/svelte/icons/smile-plus';
  import type { ChannelFeedPost } from '../../lib/api';
  import { pendingReactions, REACTIONS, toggleReaction } from '../../lib/state/channelActions.svelte';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { haptic } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { compact } from '../../lib/chats';
  import Button from '../../ui/Button.svelte';
  import IconButton from '../../ui/IconButton.svelte';

  let { post, fail }: { post: ChannelFeedPost; fail: (e: unknown) => void } = $props();
  const current = $derived(pendingReactions[post.id] ?? post);
  const names: Key[] = ['fc.reactLove', 'fc.reactLaugh', 'fc.reactWow', 'fc.reactSad', 'fc.reactFire'];
  const label = (emoji: string) => t(names[REACTIONS.findIndex((e) => e === emoji)] ?? 'fc.appHearts');
  function react(emoji: string) {
    haptic.select(); count('do.heart');
    asStudent(() => {
      if (session.me?.student?.manual) { sheets.login(); return; }
      void toggleReaction(post, emoji).catch(fail);
    });
  }
  const choices = $derived(REACTIONS.map((emoji) => ({
    label: `${emoji} ${label(emoji)}`, checked: current.pick === emoji, onselect: () => react(emoji),
  })));
</script>

<div class="reactions" role="group" aria-label={t('fc.appHearts')}>
  {#each current.picks ?? [] as r (r.emoji)}
    <Button kind="plain" size="s" on={current.pick === r.emoji} label="{label(r.emoji)}: {r.n}" onclick={() => react(r.emoji)}>
      <span aria-hidden="true">{r.emoji} {compact(r.n)}</span>
    </Button>
  {/each}
  <IconButton kind="plain" size="s" icon={SmilePlus} label={t('fc.reactChoose')} menu={choices} />
</div>

<style>
  .reactions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-2); }
</style>
