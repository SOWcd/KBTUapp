<script lang="ts">
  import { onMount } from 'svelte';

  let { label, items, index = $bindable() }: { label: string; items: string[]; index: number } = $props();
  let wheel: HTMLDivElement;

  function step() { return (wheel.firstElementChild as HTMLElement).offsetHeight; }
  function clamp(next: number) { return Math.min(items.length - 1, Math.max(0, next)); }

  function select(next: number) {
    index = clamp(next);
    wheel.scrollTop = index * step();
  }

  onMount(() => select(index));

  function key(event: KeyboardEvent) {
    const keys: Record<string, number> = { ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: items.length - 1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    select(keys[event.key]);
  }

  const id = $props.id();
</script>

<div class="column">
  <span class="fs-sub dim">{label}</span>
  <div class="wheel" bind:this={wheel} role="listbox" tabindex="0" aria-label={label} aria-activedescendant={id + '-' + index}
    onkeydown={key} onscroll={() => { index = clamp(Math.round(wheel.scrollTop / step())); }}>
    {#each items as item, i (item)}
      <button type="button" tabindex="-1" role="option" aria-selected={i === index} id={id + '-' + i}
        onclick={() => select(i)}>{item}</button>
    {/each}
  </div>
</div>

<style>
  .column { position: relative; min-width: 0; text-align: center; --step: var(--tap); }
  .column::after { content: ''; position: absolute; inset: auto 0 var(--step); height: var(--step);
    background: var(--fill); border-radius: var(--r-s); pointer-events: none; }
  .wheel { height: calc(3 * var(--step)); padding-block: var(--step); overflow-y: auto; overscroll-behavior: contain;
    scroll-snap-type: y mandatory; scrollbar-width: none; }
  .wheel::-webkit-scrollbar { display: none; }
  button { position: relative; z-index: 1; width: 100%; height: var(--step); display: block; scroll-snap-align: center; color: var(--text-2); }
  button[aria-selected='true'] { font-weight: 600; color: var(--text); }
</style>
