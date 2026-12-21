<script lang="ts">
  import type { ChannelFeedPost } from '../../lib/api';
  import { pendingVotes, votePoll } from '../../lib/state/channelActions.svelte';
  import { asStudent, session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t } from '../../lib/i18n/index.svelte';
  import { dayMonthShort, time } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';

  let { post, clock, fail }: { post: ChannelFeedPost; clock: number; fail: (e: unknown) => void } = $props();
  const poll = $derived(pendingVotes[post.id] ?? post.poll);
  const closed = $derived(!!poll && (poll.closed || poll.closes != null && poll.closes <= clock));
  const waiting = $derived(post.status !== 'live' || !post.msg || poll?.closes == null);
  function vote(choice: number) {
    haptic.select();
    asStudent(() => {
      if (session.me?.student?.manual) { sheets.login(); return; }
      void votePoll(post, choice).catch(fail);
    });
  }
</script>

{#if poll}
  <div class="poll" role="group" aria-label={t('fc.poll')}>
    {#each poll.options as option, i (i)}
      <div class="option">
        {#if !waiting && !closed && !poll.voted}
          <Button kind="gray" size="m" full onclick={() => vote(i)}>{option}</Button>
        {:else}
          <span class="answer">{option}</span>
          {#if poll.counts !== null}<span class="count">{poll.counts[i]} · {poll.total ? Math.round(poll.counts[i] / poll.total * 100) : 0}%</span>{/if}
        {/if}
      </div>
    {/each}
    <p class="note" role="status">
      {t('fc.pollTotal', { n: poll.total })} · {t(waiting ? 'fc.pollWaiting' : closed ? 'fc.pollClosed' : poll.voted ? 'fc.pollVoted' : 'fc.pollChoose')}
      {#if !waiting && !closed && poll.closes}<br />{t('fc.pollUntil', { when: `${dayMonthShort(poll.closes)}, ${time(poll.closes)}` })}{/if}
    </p>
    {#if !waiting && !closed}<p class="note">{t(poll.voted ? 'fc.pollResultsNote' : 'fc.pollVoteNote')}</p>{/if}
  </div>
{/if}

<style>
  .poll { display: flex; flex-direction: column; gap: var(--s-2); padding-top: var(--s-3); }
  .option { display: flex; align-items: center; gap: var(--s-2); min-height: var(--tap); }
  .option :global(.btn) { height: auto; min-height: var(--tap); white-space: normal; text-align: start; justify-content: flex-start; padding-block: var(--s-2); overflow-wrap: anywhere; }
  .answer { flex: 1; min-width: 0; overflow-wrap: anywhere; font: var(--type-body); color: var(--text); }
  .count { flex: none; font: var(--type-caption); color: var(--text-2); font-variant-numeric: tabular-nums; }
  .note { font: var(--type-caption); color: var(--text-3); }
</style>
