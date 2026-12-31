<script lang="ts">
  // The home-screen app, offered once per phone inside Telegram (App installHint): what it is, a phone playing the
  // owner's own recording of it (a tap on the icon, the splash, the Afisha: a real app, not a shortcut into Telegram;
  // muted, looped, resting on the Afisha; the files come with this lazy sheet, never with the app). The button opens
  // the install guide in the phone's browser.
  // `asked`: opened by the person (the app's menu, ui/places.ts): the phone's own steps
  // instead of the pitch (iOS: Safari, Share, Add to Home Screen; elsewhere the browser's install). Android phones get
  // the Google Play app instead (PlaySheet).
  import { onMount } from 'svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { once } from '../../lib/greet';
  import { onIos, openInstallGuide } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Smartphone from '@lucide/svelte/icons/smartphone';
  import clip from '../../assets/install/open.mp4';
  import poster from '../../assets/install/open.webp';

  let { overlay, asked = false }: { overlay: Overlay; asked?: boolean } = $props();
  const steps = onIos ? (['inst.i1', 'inst.i2', 'inst.i3'] as const) : (['inst.a1', 'inst.a2'] as const);
  // reduced motion: the poster (the home screen with our icon) stands still
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let video: HTMLVideoElement;
  const clipBlob = still ? null : fetch(clip).then((r) => r.blob());  // asked for before the sheet mounts

  onMount(() => {
    once('kb-install'); // shown: never again on this phone, however it ends
    // iOS plays inline without a tap only when muted is a property, not just the attribute; refused (Low Power Mode): the poster stays
    // played from a blob: iOS plays a src only with HTTP Range, and the CDN serves this file whole (gzipped)
    let url = '';
    clipBlob?.then((b) => {
      if (!video) return;
      url = URL.createObjectURL(b);
      video.src = url; video.muted = true; video.play().catch(() => {});
    }).catch(() => {});
    return () => { if (url) URL.revokeObjectURL(url); };
  });

  function add() {
    openInstallGuide();
    close(overlay.id);
  }
</script>

<Sheet {overlay} icon={Smartphone} title={t('cap.install')}>
  <div class="inst">
    <div class="phone" aria-hidden="true">
      <video bind:this={video} {poster} width="440" height="952" muted playsinline loop disablepictureinpicture disableremoteplayback></video>
    </div>
    <h2 class="t-h2">{t('inst.title')}</h2>
    {#if asked}
      <ol class="steps t-callout">{#each steps as k, i (k)}<li><i aria-hidden="true">{i + 1}</i><span>{t(k)}</span></li>{/each}</ol>
    {:else}
      <p class="t-callout">{t(onIos ? 'inst.iosText' : 'inst.text')}</p>
    {/if}
  </div>
  {#snippet footer()}
    <div class="acts">
      {#if asked}
        <Button size="l" full lit onclick={add}>{t(onIos ? 'inst.safari' : 'inst.browser')}</Button>
      {:else}
        <Button size="l" full lit onclick={add}>{t(onIos ? 'web.install' : 'inst.add')}</Button>
        <Button kind="plain" full onclick={() => close(overlay.id)}>{t('inst.later')}</Button>
      {/if}
    </div>
  {/snippet}
</Sheet>

<style>
  .inst { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); padding: var(--s-1) var(--s-1) var(--s-2); text-align: center; }
  .inst p { color: var(--text-2); text-wrap: pretty; }
  /* a phone: a black bezel around the recording, the screen's corners a real iPhone's share of its width */
  .phone { width: 148px; margin: var(--s-2) 0 var(--s-3); padding: 5px; border-radius: var(--r-xl); background: black; box-shadow: 0 0 0 0.5px var(--line-2), var(--lg-lift), 0 28px 44px -28px rgba(0, 0, 0, 0.55); animation: rise 620ms var(--ease-spring) 180ms backwards; }
  .phone video { display: block; width: 100%; height: auto; aspect-ratio: 440 / 952; border-radius: var(--r-l); background: black; object-fit: cover; pointer-events: none; }
  /* a short screen: a smaller phone, so the words under it still show without a scroll */
  @media (max-height: 700px) { .phone { width: 112px; padding: 4px; border-radius: var(--r-l); } .phone video { border-radius: var(--r-m); } }
  @media (max-height: 600px) { .phone { width: 92px; margin: 0 0 var(--s-1); } }
  @keyframes rise { from { opacity: 0; transform: translate3d(0, 14px, 0) scale(0.96); } }
  /* the steps: a numbered disc each, the words beside it, the block centred and the lines left-aligned */
  .steps { align-self: stretch; display: flex; flex-direction: column; gap: var(--s-2); margin: 0; padding: 0 var(--s-2); list-style: none; text-align: left; }
  .steps li { display: flex; align-items: center; gap: var(--s-3); }
  .steps i { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; background: var(--fill); font: 600 var(--fs-cap)/1 var(--font-text); font-style: normal; font-variant-numeric: tabular-nums; }
  .steps span { min-width: 0; color: var(--text-2); text-wrap: pretty; }
  .acts { display: flex; flex-direction: column; gap: var(--s-1); }
  @media (prefers-reduced-motion: reduce) {
    .phone { animation: none; }
  }
</style>
