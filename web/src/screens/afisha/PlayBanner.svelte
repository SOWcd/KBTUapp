<script lang="ts">
  // KBTU App on Google Play, a small card in the Afisha's flow (it covers nothing) for Android in Telegram, once the
  // person did something this launch (lib/play.ts; List draws it while the Afisha is out of sight). The whole card
  // goes to the Play Store; the cross closes it. Either tap ends it on this phone for good. Counted with the
  // anonymous totals: shown (andr.ban), tapped (andr.bango), closed (andr.banx). Its own chunk.
  import { onMount } from 'svelte';
  import X from '@lucide/svelte/icons/x';
  import { t } from '../../lib/i18n/index.svelte';
  import { playClosed } from '../../lib/play';
  import { count } from '../../lib/stats';
  import { haptic, openPlayStore } from '../../lib/tg';
  import Card from '../../ui/Card.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import PlayMark from '../../ui/PlayMark.svelte';

  let gone = $state(false);
  onMount(() => count('andr.ban'));

  function end(key: 'andr.bango' | 'andr.banx') {
    haptic.tap();
    count(key);
    try { playClosed(localStorage); } catch { /* storage blocked: gone for this launch */ }
    gone = true;
  }
  const go = () => { end('andr.bango'); openPlayStore('banner'); };
</script>

{#if !gone}
  <div class="pb">
    <Card onclick={go}>
      <span class="row">
        <span class="ic"><PlayMark size={20} /></span>
        <span class="tx">
          <b class="clamp-2">{t('andr.row')}</b>
          <span class="sub clamp-2">{t('andr.banSub')}</span>
        </span>
        <span class="x"><IconButton icon={X} label={t('andr.banHide')} kind="plain" size="s" onclick={() => end('andr.banx')} /></span>
      </span>
    </Card>
  </div>
{/if}

<style>
  .pb { --card-pad: var(--s-3); margin-top: var(--s-4); animation: pb-in 300ms var(--ease-spring) backwards; }
  @keyframes pb-in { from { opacity: 0; transform: translateY(-4px); } }
  .row { display: flex; align-items: center; gap: var(--s-3); }
  /* the mark in a neutral circle, never a coloured tile */
  .ic { flex: none; display: grid; place-items: center; width: var(--s-10); height: var(--s-10); border-radius: var(--r-full); background: var(--fill); color: var(--text); }
  .tx { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  b { font: 600 var(--fs-body)/1.25 var(--font-text); letter-spacing: -0.01em; }
  .sub { font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); }
  .x { flex: none; margin-right: calc(-1 * var(--s-1)); color: var(--text-2); }
  @media (prefers-reduced-motion: reduce) { .pb { animation: none; } }
</style>
