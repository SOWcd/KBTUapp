<script lang="ts">
  import type { Snippet } from 'svelte';
  import Glass from './Glass.svelte';
  import Icon, { type IconName } from './Icon.svelte';
  import GlassPill from './GlassPill.svelte';

  // A popover menu (G3, DESIGN.md §10.12), 8 below its trigger; more than 7 items belongs in a Sheet.
  // shortcut: placed in the flow under the trigger (absolute), so an ancestor with overflow: hidden clips it; move it to a
  // top layer (popover API) when a screen needs one there
  type Item = { label: string; icon?: IconName; checked?: boolean; danger?: boolean; onselect: () => void };
  let { sections, open = $bindable(false), align = 'end', label, trigger }: {
    sections: { label?: string; items: Item[] }[]; open?: boolean; align?: 'start' | 'end'; label: string;
    trigger: Snippet<[{ toggle: () => void; open: boolean }]>;
  } = $props();
  let root = $state<HTMLElement>();
  let list = $state<HTMLElement>();
  const choices = $derived(sections.flatMap((s) => s.items));
  const items = () => [...(list?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])];
  const close = () => { open = false; root?.querySelector<HTMLElement>('[aria-haspopup]')?.focus(); };
  $effect(() => {
    if (choices.length < 2) { if (open) open = false; return; }
    if (!open) return;
    items()[0]?.focus({ preventScroll: true });
    const away = (e: PointerEvent) => { if (!root?.contains(e.target as Node)) open = false; };
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  });
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') { e.preventDefault(); close(); return; }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const all = items(), at = all.indexOf(document.activeElement as HTMLElement);
    all[(at + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus();
  }
</script>

{#if choices.length === 1}
  <GlassPill label={choices[0].label} icon={choices[0].icon} onclick={choices[0].onselect} />
{:else if choices.length > 1}
<span class="anchor" bind:this={root}>
  <span aria-haspopup="menu" class="trigger">{@render trigger({ toggle: () => (open = !open), open })}</span>
  {#if open}
    <div class="menu {align}" role="menu" aria-label={label} tabindex="-1" bind:this={list} onkeydown={keys}>
      <Glass thick />
      {#each sections as s, i (i)}
        {#if s.label}<div class="sec" role="presentation">{s.label}</div>{/if}
        {#each s.items as it (it.label)}
          <button type="button" class="item" class:danger={it.danger} role={it.checked === undefined ? 'menuitem' : 'menuitemradio'}
            aria-checked={it.checked} onclick={() => { it.onselect(); close(); }}>
            <span class="lbl">{it.label}</span>
            {#if it.checked}<Icon name="check" size="m" />{:else if it.icon}<Icon name={it.icon} size="m" />{/if}
          </button>
        {/each}
      {/each}
    </div>
  {/if}
</span>
{/if}

<style>
  .anchor { position: relative; display: inline-flex; }
  .trigger { display: contents; }
  .menu {
    position: absolute; z-index: var(--z-menu); top: calc(100% + var(--space-2)); isolation: isolate; display: flex; flex-direction: column;
    min-width: var(--menu-min-w); max-width: var(--menu-max-w); padding: var(--space-1) 0; border-radius: var(--radius-md);
    animation: grow var(--dur-fast) var(--ease-out);
  }
  .menu:focus { outline: none; }
  .end { right: 0; transform-origin: top right; }
  .start { left: 0; transform-origin: top left; }
  @keyframes grow { from { opacity: 0; transform: scale(0.9); } }
  @media (prefers-reduced-motion: reduce) { .menu { animation-name: fade; } }
  @keyframes fade { from { opacity: 0; } }
  .sec { padding: var(--space-2) var(--space-4) var(--space-1); font: var(--type-micro); letter-spacing: var(--tracking-micro); color: var(--color-text-3); }
  .item {
    position: relative; display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); min-height: var(--size-hit); padding: 0 var(--space-4);
    border: 0; margin: 0; background: transparent; color: var(--color-text-1); font: var(--type-body); text-align: start; cursor: pointer; -webkit-tap-highlight-color: transparent;
  }
  .item + .item::before, .sec + .item::before { content: ''; position: absolute; top: 0; left: var(--space-4); right: 0; border-top: var(--hairline) solid var(--color-separator); }
  .sec + .item::before { display: none; }
  .item:active { background: var(--color-fill-1); }
  .item:focus-visible { outline: none; background: var(--color-fill-2); box-shadow: var(--focus-ring); }
  .danger { color: var(--color-danger); }
  .lbl { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
