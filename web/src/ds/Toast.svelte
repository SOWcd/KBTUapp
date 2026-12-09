<script lang="ts">
  // One message at a time above the island (DESIGN.md §10.16), solid accent; gone after 3 s, 5 s with an action
  let { text, action, onaction, ondone }: { text: string; action?: string; onaction?: () => void; ondone?: () => void } = $props();
  let el = $state<HTMLElement>();
  $effect(() => {
    if (!el || !ondone) return;
    const ms = parseFloat(getComputedStyle(el).getPropertyValue(action ? '--toast-dur-action' : '--toast-dur'));
    const t = setTimeout(ondone, ms);
    return () => clearTimeout(t);
  });
</script>

<div class="toast" role="status" aria-live="polite" bind:this={el}>
  <span>{text}</span>
  {#if action}<button type="button" onclick={onaction}>{action}</button>{/if}
</div>

<style>
  .toast {
    position: fixed; z-index: var(--z-toast); left: 50%; bottom: var(--island-clearance); transform: translateX(-50%);
    display: flex; align-items: center; gap: var(--space-4); max-width: calc(100% - var(--gutter) * 2); min-height: var(--size-hit);
    padding: var(--space-2) var(--space-4); border-radius: var(--radius-full); background: var(--color-accent); color: var(--color-on-accent);
    font: var(--type-callout-strong); animation: rise var(--dur-fast) var(--ease-out);
  }
  @keyframes rise { from { opacity: 0; } }
  button { position: relative; flex: none; border: 0; margin: 0; padding: 0; background: transparent; color: inherit; font: var(--type-callout-strong); text-decoration: underline; cursor: pointer; }
  button::before { content: ''; position: absolute; inset: calc(var(--space-3) * -1) calc(var(--space-2) * -1); }
  button:focus-visible { outline: none; box-shadow: var(--focus-ring); }
</style>
