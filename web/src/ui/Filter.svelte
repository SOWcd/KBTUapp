<script lang="ts" module>
  /** One group of choices: its options as the screen holds them (`on`), and what a tap on one does. */
  export type FilterGroup = { label?: string; options: { key: string; label: string; on: boolean; n?: number }[]; pick: (key: string) => void };
</script>

<script lang="ts">
  // The app's one filter (the Afisha's events, the Clubs' directory): a section's heading with one round button at its
  // end, never a strip of chips in the page. The button opens the choices (lib/variant.ts `filter`: a sheet of them, or
  // the pull-down); what is chosen stands as one quiet line under the heading, with Reset. The third look, `words`,
  // has no button: the choices as plain words in a row, the chosen one in the full ink over a short line.
  // A screen gives its groups and the chosen ones' names; the filtering itself stays the screen's.
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
  import { onMount, type Snippet } from 'svelte';
  import { t } from '../lib/i18n/index.svelte';
  import { open } from '../lib/state/ui.svelte';
  import { haptic } from '../lib/tg';
  import { variant } from '../lib/variant';
  import { menuAction } from './menu';

  let { groups, picked, clear, children }: { groups: FilterGroup[]; picked: string[]; clear: () => void; children: Snippet } = $props();
  const look = variant('filter');

  // the sheet is a chunk of its own, warmed once the screen is in: the tap opens it in its frame
  const sheet = () => import('./FilterSheet.svelte');
  onMount(() => { if (look === 'sheet') void sheet().catch(() => {}); });
  const tap = (g: FilterGroup, key: string) => { haptic.select(); g.pick(key); };
  const action = $derived(look === 'menu' ? menuAction(groups.flatMap((g, i) =>
    g.options.map((o, j) => ({ label: o.label, checked: o.on, line: i > 0 && j === 0, onselect: () => tap(g, o.key) }))),
    { label: t('list.f.label'), align: 'end' }) : null);
  function show(e: MouseEvent) {
    haptic.tap();
    if (look === 'menu') {
      action?.run(e);
      return;
    }
    void sheet().then((m) => open(m.default, { groups: () => groups, picked: () => picked, clear }, undefined, null)).catch(() => {});
  }
</script>

<div class="fh">
  {@render children()}
  {#if look === 'menu' ? action : look !== 'words' && groups.length}
    <button class={['fb', { on: picked.length }]} aria-label={action?.label ?? t('list.f.label')} aria-haspopup={look === 'menu' ? action?.haspopup : 'dialog'} onclick={show}>
      {#if action && !action.haspopup}{action.label}{:else}<SlidersHorizontal size={18} strokeWidth={2} />{/if}{#if picked.length}<span class="num">{picked.length}</span>{/if}
    </button>
  {/if}
</div>
{#if look === 'words' && groups.length}
  <div class="words" role="group" aria-label={t('list.f.label')}>
    {#each groups as g, i (i)}
      {#if i}<i class="sep" aria-hidden="true"></i>{/if}
      {#each g.options as o (o.key)}<button class={{ on: o.on }} aria-pressed={o.on} onclick={() => tap(g, o.key)}>{o.label}</button>{/each}
    {/each}
  </div>
{:else if picked.length}
  <p class="sum"><span class="ellipsis">{picked.join(' · ')}</span><button onclick={() => { haptic.select(); clear(); }}>{t('list.f.clear')}</button></p>
{/if}

<style>
  .fh { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); }
  .fh > :global(:first-child) { flex: 1; min-width: 0; }
  /* one ink, no glass (it lies in the content): a quiet round at rest; with something chosen it turns to the text's
     own ink and carries the count */
  .fb { position: relative; flex: none; display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-width: var(--ctl-s); height: fit-content; min-height: var(--ctl-s); padding: 4px 10px;
    border-radius: var(--r-full); background: var(--fill); color: var(--text); font: 700 var(--fs-sub)/1 var(--font-text);
    transition: transform var(--t-spring) var(--ease-bounce); -webkit-tap-highlight-color: transparent; }
  .fb::before { content: ''; position: absolute; inset: -4px; } /* 36 seen, 44 to the finger */
  .fb:active { transform: scale(0.94); transition-duration: var(--t-press); }
  .fb.on { padding: 4px var(--s-3); background: var(--text); color: var(--bg); }
  /* what is chosen: one line under the heading, Reset at its end */
  .sum { display: flex; align-items: baseline; gap: var(--s-3); margin: var(--s-2) var(--s-1) 0; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .sum span { min-width: 0; }
  .sum button { position: relative; flex: none; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--text); }
  .sum button::before { content: ''; position: absolute; inset: -14px -8px; }
  .sum button:active { opacity: 0.6; }
  /* the words: a row that runs to the screen's (or its card's) edges; --f-bleed is the room it starts on */
  .words { display: flex; align-items: center; gap: var(--s-5); overflow-x: auto; scrollbar-width: none;
    margin: var(--s-2) calc(-1 * var(--f-bleed, var(--gutter))) 0; padding: var(--s-1) calc(var(--f-bleed, var(--gutter)) + var(--s-1)); }
  .words::-webkit-scrollbar { display: none; }
  .words button { position: relative; flex: none; height: fit-content; min-height: var(--ctl-s); padding: 4px 0; font: 600 var(--fs-body)/1 var(--font-text); color: var(--text-3); white-space: nowrap; }
  .words button::before { content: ''; position: absolute; inset: -4px -8px; }
  .words button.on { color: var(--text); }
  .words button.on::after { content: ''; position: absolute; left: 0; right: 0; bottom: 2px; height: 2px; border-radius: var(--r-full); background: currentColor; }
  .sep { flex: none; width: 0.5px; height: 18px; background: var(--separator); }
</style>
