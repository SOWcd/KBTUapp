<script lang="ts">
  import Star from '@lucide/svelte/icons/star';
  import X from '@lucide/svelte/icons/x';
  import { data, canAskRating, dismissEventRating, ratingBusy, promptRatings, rateFromPrompt } from '../../lib/state/data.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { endOf } from '../../lib/eventTime';
  import { t } from '../../lib/i18n/index.svelte';

  let { now }: { now: number } = $props();
  // Pick one prompt at a time, including events that finish while this tab is still open.
  const ratePrompt = $derived.by(() => {
    if (!session.me?.student) return;
    const events = new Map([...(data.myPast === null ? data.cachedRatings : []), ...data.events, ...data.past, ...(data.myPast ?? [])].map((e) => [e.id, e]));
    return [...events.values()].filter((e) => canAskRating(e, now)).sort((a, b) => endOf(b) - endOf(a))[0];
  });

</script>

  {#if ratePrompt && promptRatings.get(ratePrompt.id)?.score !== 0 && (!ratingBusy.has(ratePrompt.id) || promptRatings.has(ratePrompt.id))}
    {@const e = ratePrompt}
    <!-- Apple's "Tap to Rate" row on a surface of its own: what it asks and of which event at the left, the five stars
         bare at the right, one tap rates; the x leaves it. Never over anything, never asked twice (canAskRating) -->
    <div class="rate">
      <span class="rate-tx"><b>{t('rate.ask')}</b><span class="ellipsis">{e.title}</span></span>
      <span class="rate-stars" role="group" aria-label={t('rate.ask')}>
        {#each [1, 2, 3, 4, 5] as score (score)}
          <button type="button" aria-label={t('rate.score', { n: score })} aria-pressed={(promptRatings.get(e.id)?.score ?? 0) >= score} onclick={() => void rateFromPrompt(e.id, score)}><Star size={22} strokeWidth={1.75} fill={(promptRatings.get(e.id)?.score ?? 0) >= score ? 'currentColor' : 'none'} /></button>
        {/each}
      </span>
      <button type="button" class="rate-x" aria-label={t('rate.dismiss')} onclick={() => void dismissEventRating(e.id)}><X size={16} /></button>
    </div>
  {/if}

<style>
  /* the rating: one row on a surface (label left, stars right, the way the App Store asks); the stars are plain line
     icons in the text's colour, each a 44 px tall target, and a pressed one fills */
  .rate { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; min-height: var(--row-h2); margin-top: var(--s-4); padding: 0 var(--s-1) 0 var(--s-4);
    border-radius: var(--r-group); background: var(--surface); box-shadow: var(--card-rim); }
  .rate-tx { min-width: 0; display: flex; flex-direction: column; gap: 1px; font: var(--type-sub); color: var(--text-2); }
  .rate-tx b { overflow: hidden; text-overflow: ellipsis; font: 600 var(--fs-body)/1.25 var(--font-text); color: var(--text); white-space: nowrap; }
  .rate-stars { display: flex; }
  .rate-stars button { display: grid; place-items: center; width: 34px; height: var(--tap); color: var(--text-2); transition: transform var(--t-fast) var(--ease); }
  .rate-stars button:active { transform: scale(1.18); color: var(--text); }
  .rate-stars button:active :global(svg) { fill: currentColor; }
  .rate-x { display: grid; place-items: center; width: 34px; height: var(--tap); color: var(--text-3); }
  .rate-x:active { opacity: 0.6; }
  /* a narrow phone: the question and the x on one line, the five stars on their own under it, spread */
  @media (max-width: 359px) {
    .rate { grid-template-columns: minmax(0, 1fr) auto; padding-top: var(--s-1); }
    .rate-x { grid-area: 1 / 2; }
    .rate-stars { grid-area: 2 / 1 / 3 / 3; justify-content: space-between; margin: 0 var(--s-2) var(--s-1) calc(-1 * var(--s-2)); }
    .rate-stars button { width: var(--tap); }
  }
</style>
