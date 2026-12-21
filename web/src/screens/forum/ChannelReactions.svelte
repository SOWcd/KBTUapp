<script lang="ts">
  import Heart from '@lucide/svelte/icons/heart';
  import SmilePlus from '@lucide/svelte/icons/smile-plus';
  import type { ChannelFeedPost } from '../../lib/api';
  import { loadChannel } from '../../lib/state/channel.svelte';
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
  const hearts = $derived(current.picks?.find((r) => r.emoji === REACTIONS[0])?.n ?? (current.picks ? 0 : current.hearts));
  const hearted = $derived(current.pick === undefined ? current.hearted : current.pick === REACTIONS[0]);
  const names: Key[] = ['fc.reactLove', 'fc.reactLaugh', 'fc.reactWow', 'fc.reactSad', 'fc.reactFire'];
  const label = (emoji: string) => t(names[REACTIONS.findIndex((e) => e === emoji)] ?? 'fc.appHearts');
  function react(emoji: string) {
    if (emoji === REACTIONS[0]) haptic.tap(); else haptic.select();
    count('do.heart');
    asStudent(() => {
      if (session.me?.student?.manual) { sheets.login(); return; }
      void toggleReaction(post, emoji).catch((e) => { fail(e); void loadChannel(); });
    });
  }
  const choices = $derived(REACTIONS.map((emoji) => ({
    label: `${emoji} ${label(emoji)}`, checked: current.pick === emoji, onselect: () => react(emoji),
  })));
</script>

<div class="reactions" role="group" aria-label={t('fc.appHearts')}>
  <button class="heart" aria-pressed={hearted} aria-label="{t('fc.appHearts')}: {hearts}" onclick={() => react(REACTIONS[0])}>
    <Heart size={18} fill={hearted ? 'currentColor' : 'none'} aria-hidden="true" />
    {#if hearts}<span aria-hidden="true">{compact(hearts)}</span>{/if}
  </button>
  {#each current.picks ?? [] as r (r.emoji)}
    {#if r.emoji !== REACTIONS[0]}
      <Button kind="plain" size="s" on={current.pick === r.emoji} label="{label(r.emoji)}: {r.n}" onclick={() => react(r.emoji)}>
        <span aria-hidden="true">{r.emoji} {compact(r.n)}</span>
      </Button>
    {/if}
  {/each}
  <IconButton kind="plain" size="s" icon={SmilePlus} label={t('fc.reactChoose')} menu={choices} />
</div>

<style>
  .reactions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-4); --plain-ink: var(--text-2); } /* grey like the heart and Share, not accent */
  .heart { position: relative; display: inline-flex; align-items: center; gap: 5px; padding: 0; min-height: 32px; border-radius: var(--r-full);
    color: var(--text-2); font: 600 var(--fs-sub)/1.2 var(--font-text); font-variant-numeric: tabular-nums; }
  .heart[aria-pressed='true'] { color: var(--danger-text); }
  .heart::before { content: ''; position: absolute; inset: -6px -12px; } /* a 44 px tap target round the small icon */
</style>
