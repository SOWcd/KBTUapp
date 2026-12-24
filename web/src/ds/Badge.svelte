<script lang="ts">
  let { variant = 'neutral', label = '' }: { variant?: 'neutral' | 'on-media' | 'live' | 'count'; label?: string | number } = $props();
</script>

<span class="badge {variant}">{#if variant === 'live'}<span class="dot" aria-hidden="true"></span>{/if}{label}</span>

<style>
  .badge {
    display: inline-flex; align-items: center; justify-content: center; gap: var(--space-1); min-height: var(--badge-h); padding: var(--space-0-5) var(--space-2);
    border-radius: var(--radius-full); font: var(--type-micro); letter-spacing: var(--tracking-micro); white-space: nowrap; font-variant-numeric: tabular-nums;
  }
  .neutral, .live { background: var(--color-fill-2); color: var(--color-text-1); }
  .on-media { background: var(--color-media-badge); color: var(--color-on-media); }
  .count { min-width: var(--badge-count-min); height: var(--badge-count-min); padding: 0 var(--space-1); background: var(--color-accent); color: var(--color-on-accent); }
  .dot { width: var(--dot-live); height: var(--dot-live); border-radius: var(--radius-full); background: var(--color-danger); animation: pulse var(--pulse-dur) var(--ease-standard) infinite; }
  @keyframes pulse { 50% { opacity: var(--disabled-opacity); } }
</style>
