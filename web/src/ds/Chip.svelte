<script lang="ts">
  import Icon, { type IconName } from './Icon.svelte';

  // filter: toggles on its own (several on); choice: one of a ChipRow mode="choice"
  let { label, selected = false, mode = 'filter', icon, count, disabled = false, onclick }: {
    label: string; selected?: boolean; mode?: 'filter' | 'choice'; icon?: IconName; count?: number; disabled?: boolean; onclick?: () => void;
  } = $props();
</script>

<button type="button" class="chip" class:selected {disabled} {onclick}
  role={mode === 'choice' ? 'radio' : undefined} aria-checked={mode === 'choice' ? selected : undefined} aria-pressed={mode === 'filter' ? selected : undefined}>
  {#if icon}<Icon name={icon} size="s" />{/if}
  {label}
  {#if count != null}<span class="n">{count}</span>{/if}
</button>

<style>
  .chip {
    position: relative; display: inline-flex; align-items: center; gap: var(--space-2); flex: none; scroll-snap-align: start;
    height: var(--chip-h); padding: 0 calc(var(--space-3) + var(--space-0-5)); /* 14: the spec has no token for it */ border: 0; margin: 0; border-radius: var(--radius-full);
    font: var(--type-callout); white-space: nowrap; background: var(--color-fill-1); color: var(--color-text-2); cursor: pointer;
    -webkit-tap-highlight-color: transparent; transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .chip::before { content: ''; position: absolute; inset: calc((var(--chip-h) - var(--size-hit)) / 2) 0; }
  .chip:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .chip:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .chip:disabled { opacity: var(--disabled-opacity); pointer-events: none; }
  .selected { background: var(--color-accent); color: var(--color-on-accent); }
  .n { font-variant-numeric: tabular-nums; }
</style>
