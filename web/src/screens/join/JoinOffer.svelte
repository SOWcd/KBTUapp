<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { api } from '../../lib/api';
  import { t } from '../../lib/i18n/index.svelte';
  import { focusBack } from '../../lib/state/sheets';
  import { close, hideChrome, removeOverlay, ui, type Overlay } from '../../lib/state/ui.svelte';
  import { inTelegram, openLink } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import StandaloneBar from '../../ui/StandaloneBar.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import { calm } from '../../ui/fold';
  import { wrapTab } from '../../ui/tabWrap';
  import { JOIN_URL } from './said';

  let { overlay }: { overlay: Overlay } = $props();
  let panel = $state<HTMLDivElement>();
  const title = `join-offer-${untrack(() => overlay.id)}`;
  const still = calm();
  let ready = $state(still);
  let joined = false;

  onMount(() => {
    overlay.ownBack = true;
    overlay.bare = true;
    const restore = hideChrome(true);
    const from = document.activeElement as HTMLElement | null;
    panel?.focus({ preventScroll: true });
    void api.joinSaid(undefined, 'show', true).catch(() => {});
    return () => { restore(); focusBack(from); };
  });

  function join() {
    if (overlay.closing) return;
    joined = true;
    void api.joinSaid('channel', 'go', true).catch(() => {});
    close(overlay.id);
    openLink(JOIN_URL.channel, !inTelegram);
  }

  $effect(() => {
    if (!overlay.closing) return;
    untrack(() => {
      if (!joined) void api.joinSaid(undefined, 'no', true).catch(() => {});
      if (!panel || calm()) return removeOverlay(overlay.id);
      panel.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 160, easing: 'ease-in', fill: 'forwards' })
        .onfinish = () => removeOverlay(overlay.id);
    });
  });
</script>

<div class="offer" class:still bind:this={panel} role="dialog" aria-modal="true" aria-labelledby={title} inert={overlay.closing} tabindex="-1"
  onkeydown={(event) => wrapTab(event, panel)}>
  <div class="scrim"></div>
  {#if ready && ui.pills && !overlay.closing}
    <div class="back"><StandaloneBar back backOnly /></div>
  {/if}
  <div class="scroll">
    <div class="card glass">
      <div class="stage" aria-hidden="true">
        <div class="halo"></div>
        <div class="medal" onanimationend={(event) => { if (event.target === event.currentTarget) ready = true; }}>
          <img src="/icon-192.png" alt="" width="192" height="192" decoding="async" />
          <span class="gleam"></span>
        </div>
      </div>
      <div class="words">
        <h2 id={title}>{t('come.offerTitle')}</h2>
        <Button size="l" full onclick={join}>
          {#snippet icon()}<span aria-hidden="true"><TelegramMark size={20} /></span>{/snippet}
          {t('come.offerGo')}
        </Button>
      </div>
    </div>
  </div>
</div>

<style>
  .offer { position: absolute; inset: 0; z-index: calc(var(--z-toast) + 1); isolation: isolate; }
  .offer:focus { outline: none; }
  .scrim { position: absolute; inset: 0; background: var(--scrim); animation: appear var(--t-base) var(--ease) both; }
  .back { animation: appear var(--t-fast) var(--ease) both; }
  .scroll { position: absolute; inset: max(var(--top), var(--head-bottom)) 0 var(--safe-bottom); display: flex;
    flex-direction: column; align-items: center; padding: var(--s-5) var(--gutter); }
  .card { position: relative; flex: none; width: min(100%, 21rem); margin-block: auto; border-radius: var(--r-2xl);
    padding: var(--s-6) var(--s-5) var(--s-5); text-align: center; }
  .stage { position: relative; isolation: isolate; display: grid; place-items: center; min-height: 10rem; perspective: 36rem; }
  .halo { position: absolute; inset: 0; background: radial-gradient(closest-side, var(--line-2), transparent);
    animation: bloom 1500ms var(--ease) both; }
  .medal { position: relative; width: 8rem; overflow: hidden; border-radius: var(--r-full); aspect-ratio: 1;
    box-shadow: var(--elev-3); animation: land 1500ms var(--ease) both; }
  .medal img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .gleam { position: absolute; inset: 0; background: linear-gradient(115deg, transparent 35%, var(--media-line) 50%, transparent 65%);
    animation: glint 1050ms 270ms var(--ease) both; }
  .words { display: grid; gap: var(--s-5); margin-top: var(--s-2); animation: rise 640ms var(--ease) both; }
  h2 { margin: 0; font: var(--type-section); letter-spacing: var(--track-section); text-wrap: balance; overflow-wrap: anywhere; }
  .words :global(.btn) { min-height: var(--ctl-l); }
  .still :is(.back, .scrim, .halo, .medal, .gleam, .words) { animation: none; }
  .still .gleam { opacity: 0; }

  @keyframes appear { from { opacity: 0; } }
  @keyframes bloom {
    from { transform: scale(.5); opacity: 0; }
    65% { transform: scale(1.15); opacity: 1; }
  }
  @keyframes land {
    from { opacity: 0; transform: translateY(24px) scale(.6) rotateY(-55deg) rotateZ(-12deg); }
    48% { opacity: 1; transform: translateY(-5px) scale(1.065) rotateY(10deg) rotateZ(3deg); }
    77% { transform: translateY(1px) scale(.99) rotateY(-2deg); }
    to { transform: none; }
  }
  @keyframes glint { from { transform: translateX(-100%); } to { transform: translateX(100%); } }
  @keyframes rise { from { opacity: 0; transform: translateY(12px); } }
</style>
