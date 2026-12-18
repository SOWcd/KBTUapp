<script lang="ts">
  import type { Snippet } from 'svelte';
  import Glass from './Glass.svelte';

  // large: in flow on a root screen; compact: the glass bar once the screen scrolls 44 px; floating: only the controls,
  // over a map or media (DESIGN.md §10.6)
  let { variant = 'large', title = '', caption, leading, trailing }: {
    variant?: 'large' | 'compact' | 'floating'; title?: string; caption?: string; leading?: Snippet; trailing?: Snippet;
  } = $props();
</script>

{#if variant === 'large'}
  <header class="large">
    <div class="words">
      {#if caption}<span class="cap">{caption}</span>{/if}
      <h1>{title}</h1>
    </div>
    {#if trailing}<div class="side">{@render trailing()}</div>{/if}
  </header>
{:else if variant === 'compact'}
  <header class="compact">
    <Glass />
    <div class="side start">{@render leading?.()}</div>
    <h1>{title}</h1>
    <div class="side end">{@render trailing?.()}</div>
  </header>
{:else}
  <div class="floating">
    <div class="side">{@render leading?.()}</div>
    <div class="side">{@render trailing?.()}</div>
  </div>
{/if}

<style>
  .large { display: flex; align-items: flex-end; gap: var(--space-3); padding: var(--space-2) var(--gutter) var(--space-3); }
  .words { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .cap { font: var(--type-callout); color: var(--color-text-2); }
  h1 { margin: 0; color: var(--color-text-1); }
  .large h1 { font: var(--type-display); letter-spacing: var(--tracking-display); text-wrap: balance; overflow-wrap: anywhere; }
  .side { display: flex; align-items: center; gap: var(--space-2); }
  .compact {
    position: fixed; z-index: var(--z-island); top: 0; left: 0; right: 0; isolation: isolate; display: grid; grid-template-columns: 1fr auto 1fr; align-items: center;
    height: calc(var(--topbar-h) + var(--safe-top)); padding: var(--safe-top) var(--space-2) 0;
  }
  .compact :global(.gl) { border-width: 0 0 var(--hairline); box-shadow: none; }
  .compact h1 { font: var(--type-headline); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .end { justify-content: flex-end; }
  .floating {
    position: fixed; z-index: var(--z-island); top: var(--float-top); left: var(--space-4); right: var(--space-4);
    display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); pointer-events: none;
  }
  .floating .side { pointer-events: auto; }
</style>
