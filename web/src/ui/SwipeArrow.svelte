<script lang="ts">
  // The arrow a swipe to answer brings in (swipeReply.ts puts it in the row only while a finger swipes): it stands past
  // the row's right end and comes in with it. A ring closes round it as the finger goes; closed, letting go answers: the
  // disc turns to ink and gives a small pop. For the eye alone: a screen reader has the row's own "Reply".
  import Reply from '@lucide/svelte/icons/reply';

  let k = $state(0), full = $state(false);
  /** how far the finger has come, 0 to 1, and whether letting go answers */
  export function fill(to: number, ready: boolean): void { k = to; full = ready; }
</script>

<span class="arrow" class:full aria-hidden="true" style:opacity={Math.min(1, k * 1.6)} style:--k={k}>
  {#if !full}<svg viewBox="0 0 32 32"><circle cx="16" cy="16" r="15" pathLength="1" stroke-dasharray="1" stroke-dashoffset={1 - k} /></svg>{/if}
  <Reply size={17} strokeWidth={2.2} />
</span>

<style>
  .arrow { position: absolute; left: calc(100% + 6px); top: 50%; width: 32px; height: 32px; margin-top: -16px; display: grid; place-items: center; border-radius: var(--r-full);
    background: var(--fill); color: var(--text); transform: scale(calc(0.7 + 0.3 * var(--k))); pointer-events: none; }
  .full { background: var(--text); color: var(--bg); animation: pop var(--t-base) var(--ease); }
  @keyframes pop { 40% { transform: scale(1.18); } }
  :global(html.lowfx) .full { animation: none; }
  svg { position: absolute; inset: 0; transform: rotate(-90deg); fill: none; stroke: currentColor; stroke-width: 2; }
</style>
