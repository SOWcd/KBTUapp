<script lang="ts">
  // The campus map's sheet (the keypad, the ways): a solid card floating clear of the screen's sides and bottom with
  // every corner round, as the app's partial sheets do (ui/Sheet); its head is the caller's, the close button beside
  // it. It covers the map's bottom (data-cover: the map frames what it finds above it). `label` makes it a dialog over
  // a scrim, and a tap on the scrim closes it. --in: the radius of what sits right inside its padding.
  // `island` (the room found): what is glanced at while the map is read, so a low glass island where the search pill
  // stood, of one family with the floors above it and a way's step (RouteUI .card), never a slab.
  // It comes and goes with the map's other bottom pieces, one mover at a time (mapRise.ts).
  import { statusLayer } from '../../lib/statusColor';
  import { onMount, type Snippet } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import IconButton from '../../ui/IconButton.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { wrapTab } from '../../ui/tabWrap';
  import { glass } from '../../ui/glass';
  import { rises, sinks, held } from './mapRise';

  let { label, under = false, island = false, onclose, head, children }: { label?: string; under?: boolean /* another sheet stands over it */; island?: boolean; onclose: () => void; head: Snippet; children?: Snippet } = $props();
  const lit = (node: HTMLElement) => (island ? glass(node) : undefined); // the island's rim takes the tilt's light, as the step's card

  let el: HTMLElement;
  // the dialog and the keyboard, as in a Sheet: focus into it, Tab kept in it, then back to the opener, or to the piece
  // that stands there now (a room was found: its card covers the search). Another dialog has taken the focus: left there
  onMount(() => {
    if (!label) return;
    const from = document.activeElement as HTMLElement | null, node = el, root = node.parentElement;
    node.addEventListener('keydown', (e) => wrapTab(e, node));
    node.focus({ preventScroll: true });
    return () => {
      const at = document.activeElement;
      if (at && at !== document.body && !node.contains(at)) return;
      const back = from?.isConnected && !from.closest('[inert]') ? from : root?.querySelector<HTMLElement>('[data-cover]');
      back?.focus({ preventScroll: true });
    };
  });
</script>

{#if label}<div class="scrim" use:statusLayer onclick={onclose} aria-hidden="true" out:held|global></div>{/if}
<div class="msheet" class:over={!!label} class:low={island} class:glass={island} bind:this={el} tabindex="-1" data-cover role={label ? 'dialog' : undefined} aria-modal={label ? 'true' : undefined} aria-label={label} inert={under} use:lit use:rises out:sinks|global>
  <div class="head">{@render head()}<IconButton icon={X} label={t('common.close')} size="s" onclick={onclose} /></div>
  {@render children?.()}
</div>

<style>
  .scrim { position: absolute; inset: 0; z-index: 5; background: var(--scrim); }
  .msheet { --gap: 6px; --in: calc(var(--r-xl) + var(--gap) - var(--s-3)); position: absolute; z-index: 4; left: var(--gap); right: var(--gap); bottom: var(--gap);
    padding: var(--s-3) var(--s-3) max(var(--s-3), var(--safe-bottom)); border-radius: calc(var(--r-xl) + var(--gap)); color: var(--text); }
  .msheet:not(.low) { background: var(--sheet); box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4); }
  .msheet:focus { outline: none; }
  .msheet.over { z-index: 6; }
  .head { display: flex; align-items: center; gap: var(--s-3); margin-bottom: var(--s-3); }
  /* the island: the glass is base.css's (.glass, thick: a card over the map), here only where it stands, at the
     floating bars' foot as a step's card. A container: what stands in it folds by its width, not the phone's */
  .low { left: 10px; right: 10px; bottom: var(--float-bottom); padding: var(--s-3); border-radius: var(--r-xl); container-type: inline-size; }
  .low .head { gap: var(--s-2); }
  .low .head:last-child { margin-bottom: 0; }
</style>
