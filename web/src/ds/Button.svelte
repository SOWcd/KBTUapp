<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon, { type IconName } from './Icon.svelte';
  import Spinner from './Spinner.svelte';

  let { variant = 'secondary', size = 'm', icon, loading = false, disabled = false, full = false, href, type = 'button', onclick, children }: {
    variant?: 'primary' | 'secondary' | 'ghost' | 'destructive'; size?: 's' | 'm' | 'l'; icon?: IconName; loading?: boolean;
    disabled?: boolean; full?: boolean; href?: string; type?: 'button' | 'submit'; onclick?: (e: MouseEvent) => void; children: Snippet;
  } = $props();
</script>

{#snippet inner()}
  <span class="label" class:hide={loading}>
    {#if icon}<Icon name={icon} size="m" />{/if}
    {@render children()}
  </span>
  {#if loading}<span class="busy"><Spinner /></span>{/if}
{/snippet}

{#if href && !disabled}
  <a class="bt {variant} {size}" class:fw={full} {href}>{@render inner()}</a>
{:else}
  <button class="bt {variant} {size}" class:fw={full} {type} disabled={disabled || loading} aria-busy={loading || undefined} {onclick}>{@render inner()}</button>
{/if}

<style>
  .bt {
    position: relative; display: inline-flex; align-items: center; justify-content: center; border: 0; margin: 0;
    border-radius: var(--radius-full); text-decoration: none; cursor: pointer; -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .bt:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .bt:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .bt:disabled:not([aria-busy]) { opacity: var(--disabled-opacity); pointer-events: none; }
  .bt[aria-busy] { pointer-events: none; }
  .label { display: inline-flex; align-items: center; gap: var(--space-2); min-width: 0; overflow-wrap: anywhere; }
  .hide { visibility: hidden; } /* the label keeps the width while the spinner shows */
  .busy { position: absolute; inset: 0; display: grid; place-items: center; }
  .l { min-height: var(--control-l); padding: var(--space-1) var(--space-6); font: var(--type-headline); }
  .m { min-height: var(--control-m); padding: var(--space-1) var(--space-5); font: var(--type-callout-strong); }
  .s { min-height: var(--control-s); padding: var(--space-1) var(--space-3); font: var(--type-caption-strong); }
  .s::before { content: ''; position: absolute; inset: calc((var(--control-s) - var(--size-hit)) / 2) 0; }
  .primary { background: var(--color-accent); color: var(--color-on-accent); }
  .secondary { background: var(--color-fill-2); color: var(--color-text-1); }
  .ghost { background: transparent; color: var(--color-text-1); }
  .destructive { background: var(--color-fill-2); color: var(--color-danger); }
  .fw { display: flex; width: 100%; }
</style>
