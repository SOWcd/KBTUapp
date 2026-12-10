<script lang="ts">
  import Glass from './Glass.svelte';
  import Icon, { type IconName } from './Icon.svelte';

  // The bottom island (G1, DESIGN.md §10.5). Tapping the open tab calls onreselect (scroll to top, then pop to root).
  let { items, value = $bindable(), label, hidden = false, onreselect }: {
    items: { id: string; label: string; icon: IconName; badge?: boolean }[]; value: string; label: string; hidden?: boolean; onreselect?: () => void;
  } = $props();
</script>

<nav class="isl" class:hidden aria-label={label} inert={hidden}>
  <Glass />
  <div class="tabs" role="tablist">
    {#each items as t (t.id)}
      <button type="button" role="tab" aria-selected={t.id === value} onclick={() => (t.id === value ? onreselect?.() : (value = t.id))}>
        <span class="ico"><Icon name={t.icon} fill={t.id === value} />{#if t.badge}<span class="dot" aria-hidden="true"></span>{/if}</span>
        <span class="lbl">{t.label}</span>
      </button>
    {/each}
  </div>
</nav>

<style>
  .isl {
    position: fixed; z-index: var(--z-island); left: 0; right: 0; bottom: var(--island-bottom); margin: 0 auto; isolation: isolate;
    width: calc(100% - var(--space-8)); max-width: var(--island-max-w); height: var(--island-h); border-radius: var(--radius-full);
    transition: transform var(--dur-base) var(--ease-standard);
  }
  .hidden { transform: translateY(calc(100% + var(--island-bottom) + var(--space-4))); }
  .tabs { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; height: 100%; padding: calc((var(--island-h) - var(--island-item-h)) / 2); }
  button {
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-0-5); border: 0; margin: 0;
    border-radius: var(--radius-full); background: transparent; color: var(--color-text-2); cursor: pointer; -webkit-tap-highlight-color: transparent;
    transition: background-color var(--dur-fast) var(--ease-standard);
  }
  button[aria-selected='true'] { background: var(--color-fill-2); color: var(--color-text-1); }
  button:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .ico { position: relative; display: inline-flex; }
  .dot { position: absolute; top: 0; right: calc(var(--dot-tab) * -0.5); width: var(--dot-tab); height: var(--dot-tab); border-radius: var(--radius-full); background: var(--color-accent); }
  .lbl { font: var(--type-micro); letter-spacing: var(--tracking-micro); white-space: nowrap; }
</style>
