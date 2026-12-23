<script lang="ts">
  import Glass from './Glass.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  // A floating text control over a map or media (G2, part of TopBar `floating`, DESIGN.md §10.6)
  let { label, icon, chevron = false, haspopup, onclick }: { label: string; icon?: IconName; chevron?: boolean; haspopup?: 'menu'; onclick?: (e: MouseEvent) => void } = $props();
</script>

<button type="button" class="pill" aria-haspopup={haspopup} {onclick}>
  <Glass />
  {#if icon}<Icon name={icon} size="m" />{/if}
  {label}
  {#if chevron}<Icon name="chevron-down" size="s" />{/if}
</button>

<style>
  .pill {
    position: relative; isolation: isolate; display: inline-flex; align-items: center; gap: var(--space-2); height: var(--control-m); padding: 0 var(--space-4);
    border: 0; margin: 0; border-radius: var(--radius-full); background: transparent; color: var(--color-text-1); font: var(--type-callout-strong); white-space: nowrap;
    cursor: pointer; -webkit-tap-highlight-color: transparent; transition: transform var(--dur-instant) var(--ease-standard), opacity var(--dur-instant) var(--ease-standard);
  }
  .pill:active { transform: scale(var(--press-scale)); opacity: var(--press-opacity); }
  .pill:focus-visible { outline: none; box-shadow: var(--focus-ring); }
</style>
