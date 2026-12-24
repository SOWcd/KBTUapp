<script lang="ts">
  import Glass from './Glass.svelte';
  import Icon from './Icon.svelte';
  import IconButton from './IconButton.svelte';

  // island: the bottom glass search (G1) on Map and Search; inline: in-page filtering (DESIGN.md §10.7)
  let { variant = 'inline', value = $bindable(''), placeholder, label, clearLabel, autofocus = false, onsubmit }: {
    variant?: 'island' | 'inline'; value?: string; placeholder: string; label: string; clearLabel: string; autofocus?: boolean; onsubmit?: (q: string) => void;
  } = $props();
</script>

<form class="bar v-{variant}" role="search" onsubmit={(e) => { e.preventDefault(); onsubmit?.(value); }}>
  {#if variant === 'island'}<Glass />{/if}
  <span class="ico"><Icon name="search" size="m" /></span>
  <!-- svelte-ignore a11y_autofocus -->
  <input type="search" bind:value {placeholder} aria-label={label} enterkeyhint="search" {autofocus} />
  {#if value}<IconButton icon="x" size="s" label={clearLabel} onclick={() => (value = '')} />{/if}
</form>

<style>
  .bar { position: relative; isolation: isolate; display: flex; align-items: center; gap: var(--space-2); padding: 0 var(--space-1) 0 var(--space-4); border-radius: var(--radius-full); }
  .v-inline { min-height: var(--control-m); background: var(--color-fill-1); }
  .v-island {
    position: fixed; z-index: var(--z-island); left: 0; right: 0; bottom: var(--island-bottom); margin: 0 auto;
    width: calc(100% - var(--space-8)); max-width: var(--island-max-w); min-height: var(--island-search-h);
  }
  .ico { display: inline-flex; color: var(--color-text-2); }
  input {
    flex: 1; min-width: 0; align-self: stretch; padding: var(--space-1) 0; margin: 0; border: 0; background: transparent; font: var(--type-body); color: var(--color-text-1);
    -webkit-appearance: none; appearance: none;
  }
  input::placeholder { color: var(--color-text-3); }
  input::-webkit-search-cancel-button { display: none; }
  input:focus { outline: none; }
  .bar:has(input:focus-visible) { box-shadow: var(--focus-ring); }
</style>
