<script lang="ts">
  import type { Snippet } from 'svelte';
  // Chip's row (DESIGN.md §10.3): a sideways scroll that bleeds to the screen's edge and starts at the gutter
  let { label, mode = 'filter', children }: { label: string; mode?: 'filter' | 'choice'; children: Snippet } = $props();
</script>

<div class="row" role={mode === 'choice' ? 'radiogroup' : 'group'} aria-label={label}>{@render children()}</div>

<style>
  .row {
    display: flex; gap: var(--space-2); overflow-x: auto; scrollbar-width: none; scroll-snap-type: x proximity;
    margin: 0 calc(var(--gutter) * -1); padding: var(--space-1) var(--gutter); scroll-padding: 0 var(--gutter);
  }
  .row::-webkit-scrollbar { display: none; }
</style>
