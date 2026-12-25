<script lang="ts">
  // The way into the semester recap: one row of the ticket's black glass at the top of the Afisha, under the circles,
  // with the app's live sphere in it, so it is seen on the first screen without a push. There only while recapOpen()
  // (List.svelte), so it leaves with the recap. The sphere comes in its own chunk into a box kept for it: nothing jumps.
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import { t } from '../../lib/i18n/index.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { overlays, ui } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';

  let seen = $state(true); // scrolled away, the sphere draws nothing
  const watch = (el: Element) => { const io = new IntersectionObserver(([e]) => (seen = e.isIntersecting)); io.observe(el); return () => io.disconnect(); };
</script>

<button type="button" class="rdoor theme-dark" {@attach watch} onclick={() => { haptic.tap(); void sheets.recap(); }}>
  <span class="orb">{#await import('../assistant/Sphere.svelte') then m}<m.default size={40} energy={0.3} hold={!seen || overlays.length > 0 || ui.tab !== 'afisha'} />{/await}</span>
  <span class="tx"><b>{t('recap.door')}</b><span>{t('recap.doorSub')}</span></span>
  <ChevronRight size={18} aria-hidden="true" />
</button>

<style>
  .rdoor { display: flex; align-items: center; gap: var(--s-3); box-sizing: border-box; width: 100%; min-height: var(--row-h2); margin: 0 0 var(--s-4);
    border: 0; padding: var(--s-2) var(--s-3); border-radius: var(--r-l); background: var(--ticket-glass); box-shadow: inset 0 0 0 1px var(--ticket-line);
    color: white; text-align: start; cursor: pointer; -webkit-tap-highlight-color: transparent; transition: transform var(--t-spring) var(--ease-bounce); }
  .rdoor:active { transform: scale(0.98); transition-duration: var(--t-press); }
  .orb { flex: none; width: 40px; height: 40px; }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .tx b { font: var(--type-row); font-weight: 600; }
  .tx span { font: var(--type-sub); color: var(--ticket-text-2); }
  .rdoor :global(svg) { flex: none; color: var(--ticket-text-2); }
</style>
