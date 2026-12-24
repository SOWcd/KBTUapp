<script lang="ts">
  // KBTU App on Google Play, a small row in the Afisha's flow, over the day's cards (it covers nothing), for Android in
  // Telegram, once the person did something this launch (lib/play.ts; Today26 loads it then). Drawn only while the
  // Afisha is away or under a sheet, so nothing on screen jumps; then it stays. The row goes to the Play Store; the
  // cross closes it. Either tap ends it on this phone for good. Counted with the anonymous totals: shown (andr.ban),
  // tapped (andr.bango), closed (andr.banx). Its own chunk, on the new design system (inside Today26's .ds).
  import { t } from '../../lib/i18n/index.svelte';
  import { playBanner, playClosed } from '../../lib/play';
  import { count } from '../../lib/stats';
  import { haptic, inTelegram, onAndroid, openPlayStore } from '../../lib/tg';
  import { session } from '../../lib/state/session.svelte';
  import { overlays, ui } from '../../lib/state/ui.svelte';
  import IconButton from '../../ds/IconButton.svelte';
  import PlayMark from '../../ui/PlayMark.svelte';

  let on = $state(false), gone = $state(false);
  // no account yet (its answer failed) or the store's reviewer: no offer; storage blocked: never shown
  function due(): boolean {
    let store: Storage;
    try { store = localStorage; } catch { return false; }
    return playBanner({ telegram: inTelegram, android: onAndroid, hasApp: !!session.me?.androidApp || !session.me || !!session.me.demo, acted: ui.acted }, store);
  }
  $effect(() => { if (!on && (ui.tab !== 'afisha' || overlays.length) && due()) { on = true; count('andr.ban'); } });

  function end(key: 'andr.bango' | 'andr.banx') {
    haptic.tap();
    count(key);
    try { playClosed(localStorage); } catch { /* storage blocked: gone for this launch */ }
    gone = true;
  }
  const go = () => { end('andr.bango'); openPlayStore('banner'); };
</script>

{#if on && !gone}
  <div class="pb">
    <button type="button" class="go" onclick={go}>
      <span class="ic"><PlayMark size={20} /></span>
      <span class="tx">
        <span class="title">{t('andr.row')}</span>
        <span class="sub">{t('andr.banSub')}</span>
      </span>
    </button>
    <IconButton icon="x" label={t('common.close')} size="s" onclick={() => end('andr.banx')} />
  </div>
{/if}

<style>
  /* a grouped row of its own: surface-1, radius md; the cross beside the row's button, never inside it */
  .pb { display: flex; align-items: center; gap: var(--space-1); margin-bottom: var(--space-3); padding-right: var(--space-2); border-radius: var(--radius-md);
    background: var(--color-surface-1); color: var(--color-text-1); animation: pb-in var(--dur-base) var(--ease-out) backwards; }
  @keyframes pb-in { from { opacity: 0; transform: translateY(calc(-1 * var(--space-1))); } }
  .go { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--space-3); min-height: var(--row-h-lg); margin: 0; border: 0; padding: var(--space-2) 0 var(--space-2) var(--space-4);
    border-radius: var(--radius-md); background: transparent; color: inherit; text-align: start; cursor: pointer; -webkit-tap-highlight-color: transparent;
    transition: opacity var(--dur-instant) var(--ease-standard); }
  .go:active { opacity: var(--press-opacity); }
  .go:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  /* the mark in a neutral circle, never a coloured tile */
  .ic { flex: none; display: grid; place-items: center; width: var(--space-10); height: var(--space-10); border-radius: var(--radius-full); background: var(--color-fill-2); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .title { font: var(--type-callout-strong); }
  .sub { font: var(--type-caption); color: var(--color-text-2); }
  @media (prefers-reduced-motion: reduce) { .pb { animation: none; } }
</style>
