<script lang="ts">
  let { options, value = $bindable(), label }: { options: { value: string; label: string }[]; value: string; label: string } = $props();
  const at = $derived(Math.max(0, options.findIndex((o) => o.value === value)));
</script>

<div class="sgc" role="radiogroup" aria-label={label} style:--n={options.length} style:--at={at}>
  <span class="thumb" aria-hidden="true"></span>
  {#each options as o (o.value)}
    <button type="button" role="radio" aria-checked={o.value === value} onclick={() => (value = o.value)}>{o.label}</button>
  {/each}
</div>

<style>
  .sgc {
    position: relative; isolation: isolate; display: grid; grid-template-columns: repeat(var(--n), 1fr); height: var(--segment-h);
    padding: var(--space-0-5); border-radius: var(--radius-full); background: var(--color-fill-1);
  }
  .thumb {
    position: absolute; z-index: calc(var(--z-base) - 1); top: var(--space-0-5); bottom: var(--space-0-5); left: var(--space-0-5);
    width: calc((100% - var(--space-0-5) * 2) / var(--n)); border-radius: var(--radius-full);
    background: var(--color-segment-thumb); box-shadow: var(--shadow-thumb);
    transform: translateX(calc(var(--at) * 100%)); transition: transform var(--dur-fast) var(--ease-standard);
  }
  button {
    position: relative; border: 0; margin: 0; padding: 0 var(--space-2); background: transparent; border-radius: var(--radius-full);
    font: var(--type-caption-strong); color: var(--color-text-2); cursor: pointer; -webkit-tap-highlight-color: transparent; white-space: nowrap;
  }
  button::before { content: ''; position: absolute; inset: calc((var(--segment-h) - var(--size-hit)) / 2) 0; }
  button[aria-checked='true'] { color: var(--color-text-1); }
  button:focus-visible { outline: none; box-shadow: var(--focus-ring); }
</style>
