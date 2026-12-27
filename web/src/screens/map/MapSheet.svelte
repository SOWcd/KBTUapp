<script lang="ts">
  // The campus map's sheet (the room found, the keypad, the ways): a solid card floating clear of the screen's sides
  // and bottom with every corner round, as the app's partial sheets do (ui/Sheet); its head is the caller's, the close
  // button beside it. It covers the map's bottom (data-cover: the map frames what it finds above it). `label` makes it
  // a dialog over a scrim, and a tap on the scrim closes it. --in: the radius of what sits right inside its padding.
  // It comes and goes with the map's other bottom pieces, one mover at a time (mapRise.ts).
  import { onMount, type Snippet } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import IconButton from '../../ui/IconButton.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { wrapTab } from '../../ui/tabWrap';
  import { rises, sinks, held } from './mapRise';

  let { label, under = false, onclose, head, children }: { label?: string; under?: boolean /* another sheet stands over it */; onclose: () => void; head: Snippet; children: Snippet } = $props();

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

{#if label}<div class="scrim" onclick={onclose} aria-hidden="true" out:held|global></div>{/if}
<div class="msheet" class:over={!!label} bind:this={el} tabindex="-1" data-cover role={label ? 'dialog' : undefined} aria-modal={label ? 'true' : undefined} aria-label={label} inert={under} use:rises out:sinks|global>
  <div class="head">{@render head()}<IconButton icon={X} label={t('common.close')} size="s" onclick={onclose} /></div>
  {@render children()}
</div>

<style>
  .scrim { position: absolute; inset: 0; z-index: 5; background: var(--scrim); }
  .msheet { --gap: 6px; --in: calc(var(--r-xl) + var(--gap) - var(--s-3)); position: absolute; z-index: 4; left: var(--gap); right: var(--gap); bottom: var(--gap);
    padding: var(--s-3) var(--s-3) max(var(--s-3), var(--safe-bottom)); border-radius: calc(var(--r-xl) + var(--gap)); background: var(--sheet); color: var(--text);
    box-shadow: inset 0 1px 0 var(--line-2), var(--elev-4); }
  .msheet:focus { outline: none; }
  .msheet.over { z-index: 6; }
  .head { display: flex; align-items: center; gap: var(--s-3); margin-bottom: var(--s-3); }
</style>
