<script lang="ts">
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
  // The filter's choices as a sheet (ui/Filter opens it): each group under its name, two columns of plain cells, the
  // chosen ones in the text's own ink with a check. A tap applies at once, the list behind is already narrowed; Back,
  // the scrim or a pull close it. `groups` and `picked` are read live from the screen that opened it.
  import Check from '@lucide/svelte/icons/check';
  import { t } from '../lib/i18n/index.svelte';
  import type { Overlay } from '../lib/state/ui.svelte';
  import { haptic } from '../lib/tg';
  import Button from './Button.svelte';
  import type { FilterGroup } from './Filter.svelte';
  import Sheet from './Sheet.svelte';

  let { overlay, groups, picked, clear }: { overlay: Overlay; groups: () => FilterGroup[]; picked: () => string[]; clear: () => void } = $props();
  const all = $derived(groups()), n = $derived(picked().length);
</script>

<Sheet {overlay} icon={SlidersHorizontal} title={t('list.f.label')} heading={t('list.f.label')}>
  {#snippet actions()}
    {#if n}<Button kind="plain" size="s" onclick={() => { haptic.select(); clear(); }}>{t('list.f.clear')}</Button>{/if}
  {/snippet}
  <div class="fs">
    {#each all as g, i (i)}
      {#if g.label}<h3>{g.label}</h3>{/if}
      <div class="grid" role="group" aria-label={g.label ?? t('list.f.label')}>
        {#each g.options as o (o.key)}
          <button class={{ on: o.on }} aria-pressed={o.on} onclick={() => { haptic.select(); g.pick(o.key); }}>
            <span class="ellipsis">{o.label}</span>
            {#if o.on}<Check size={16} strokeWidth={2.5} />{:else if o.n != null}<i class="num">{o.n}</i>{/if}
          </button>
        {/each}
      </div>
    {/each}
  </div>
</Sheet>

<style>
  .fs { display: flex; flex-direction: column; padding: var(--s-1) var(--s-1) var(--s-2); }
  h3 { margin: var(--s-5) var(--s-1) var(--s-2); font: 600 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); }
  .grid button { display: flex; align-items: center; justify-content: space-between; gap: var(--s-2); min-width: 0; height: var(--tap); padding: 0 14px;
    border-radius: var(--r-m); background: var(--fill); color: var(--text); font: 600 var(--fs-body)/1 var(--font-text); text-align: left;
    transition: transform var(--t-spring) var(--ease-bounce); -webkit-tap-highlight-color: transparent; }
  .grid button:active { transform: scale(0.97); transition-duration: var(--t-press); }
  .grid button.on { background: var(--text); color: var(--bg); }
  .grid span { min-width: 0; }
  .grid :global(svg) { flex: none; }
  .grid i { flex: none; font: 500 var(--fs-sub)/1 var(--font-text); font-style: normal; color: var(--text-3); }
</style>
