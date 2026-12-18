<script lang="ts">
  import type { Snippet } from 'svelte';
  // ListRow's grouped container (DESIGN.md §10.9): surface-1, radius md, hairlines between rows
  let { label, children }: { label?: string; children: Snippet } = $props();
</script>

<div class="ds-group" role={label ? 'group' : undefined} aria-label={label}>{@render children()}</div>

<style>
  .ds-group { display: flex; flex-direction: column; overflow: hidden; border-radius: var(--radius-md); background: var(--color-surface-1); }
</style>
