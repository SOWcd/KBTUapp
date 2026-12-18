<script lang="ts">
  import Glass from './Glass.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  let { icon, label, size = 'm', variant = 'plain', selected = false, fill = false, disabled = false, onclick }: {
    icon: IconName; label: string; size?: 'm' | 's'; variant?: 'plain' | 'filled' | 'glass'; selected?: boolean; fill?: boolean;
    disabled?: boolean; onclick?: (e: MouseEvent) => void;
  } = $props();
</script>

<button type="button" class="ib {size} {variant}" class:selected aria-label={label} aria-pressed={selected || undefined} {disabled} {onclick}>
  {#if variant === 'glass' && !selected}<Glass />{/if}
  <Icon name={icon} size={size === 's' ? 'm' : 'l'} fill={fill || selected} />
</button>

<style>
  .ib {
    position: relative; isolation: isolate; display: inline-grid; place-items: center; flex: none; border: 0; margin: 0; padding: 0;
    border-radius: var(--radius-full); background: transparent; color: var(--color-text-1); cursor: pointer; -webkit-tap-highlight-color: transparent;
    transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .ib:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .ib:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .ib:disabled { opacity: var(--disabled-opacity); pointer-events: none; }
  .m { width: var(--control-m); height: var(--control-m); }
  .s { width: var(--control-s); height: var(--control-s); }
  .s::before { content: ''; position: absolute; inset: calc((var(--control-s) - var(--size-hit)) / 2); }
  .filled { background: var(--color-fill-2); }
  .selected { background: var(--color-accent); color: var(--color-on-accent); }
</style>
