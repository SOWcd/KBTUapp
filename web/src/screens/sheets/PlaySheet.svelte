<script lang="ts">
  // KBTU App on Google Play, asked for: from the floating button and the bot's link ?startapp=android (never by itself:
  // the entry has no offer, the Afisha's banner comes after an action, lib/play.ts). The app's icon, one line on what it
  // gives, the button to the Play Store (the phone's own Play app, outside Telegram) and "Not now". Counted with the
  // anonymous totals: shown (andr.sheet), tapped (andr.go), closed without the tap (andr.later: "Not now", Back, the scrim).
  import { onMount } from 'svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { count } from '../../lib/stats';
  import { haptic, openPlayStore } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import PlayMark from '../../ui/PlayMark.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  let went = false;

  onMount(() => {
    count('andr.sheet');
    return () => { if (!went) count('andr.later'); };
  });

  function go() {
    went = true;
    haptic.tap();
    count('andr.go');
    openPlayStore('invite');
    close(overlay.id);
  }
</script>

{#snippet mark()}<PlayMark size={20} />{/snippet}

<Sheet {overlay} icon={PlayMark} title={t('andr.cap')}>
  <div class="andr">
    <img class="mark" src="/icon-192.png" alt="" width="84" height="84" />
    <h2 class="t-h2">{t('andr.title')}</h2>
    <p class="t-callout">{t('andr.text')}</p>
  </div>
  {#snippet footer()}
    <div class="acts">
      <Button size="l" full lit icon={mark} onclick={go}>{t('andr.go')}</Button>
      <Button kind="plain" full onclick={() => close(overlay.id)}>{t('andr.later')}</Button>
    </div>
  {/snippet}
</Sheet>

<style>
  .andr { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); padding: var(--s-1) var(--s-1) var(--s-2); text-align: center; }
  .andr h2 { text-wrap: balance; }
  .andr p { max-width: 300px; color: var(--text-2); text-wrap: pretty; }
  /* the app's own icon, lifted off the glass as it sits on a home screen */
  .mark { display: block; width: 84px; height: 84px; margin: var(--s-2) 0; border-radius: var(--r-l); box-shadow: 0 0 0 0.5px var(--line-2), var(--lg-lift), 0 22px 36px -22px var(--accent); animation: rise 620ms var(--ease-spring) 180ms backwards; }
  .acts { display: flex; flex-direction: column; gap: var(--s-1); }
  @keyframes rise { from { opacity: 0; transform: translate3d(0, 14px, 0) scale(0.96); } }
  @media (max-height: 640px) { .mark { width: 64px; height: 64px; margin: 0; border-radius: var(--r-m); } }
  @media (prefers-reduced-motion: reduce) { .mark { animation: none; } }
</style>
