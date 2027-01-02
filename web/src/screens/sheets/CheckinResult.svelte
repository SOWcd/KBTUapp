<script lang="ts" module>
  /** What a scan of a check-in QR came to (lib/state/links.ts checkIn): counted, counted before, leaving, waiting for
   *  the sign-in, or one of the refusals */
  export type CiKind = 'done' | 'again' | 'left' | 'wait' | 'old' | 'closed' | 'early' | 'no' | 'notIn' | 'offline' | 'error';
</script>

<script lang="ts">
  // A scan of a check-in QR answered in the middle of the screen (people couldn't tell from a toast whether they were
  // in). A check drawn on a disc, one line, the session's name and the minute. Calm: no confetti, one success haptic.
  import { onMount } from 'svelte';
  import { close, removeOverlay, hideChrome, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { time, nowTs } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import { calm } from '../../ui/fold';
  import Button from '../../ui/Button.svelte';
  import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';

  let { overlay, kind, title, guests = false, onsign }: { overlay: Overlay; kind: CiKind; title: string; guests?: boolean; onsign?: () => void } = $props();

  const ok = $derived(kind === 'done' || kind === 'again' || kind === 'left');
  const at = time(nowTs());
  const HEAD = { done: 'ci.hDone', again: 'ci.hAgain', left: 'ci.hLeft', wait: 'ci.hWait', old: 'ci.hOld', closed: 'ci.closed', early: 'scan.notOpen', no: 'ci.hNo', notIn: 'ci.hNotIn', offline: 'common.offline', error: 'common.error' } as const;
  const head = $derived(t(HEAD[kind]));
  // the line under the name: the minute it counted (a second scan: that it isn't needed, never "now" as if it counted again); a refusal says what to do
  const sub = $derived(kind === 'again' ? t('ci.againText') : ok ? at : kind === 'wait' ? t('ci.waitText') : kind === 'old' ? t('ci.oldText')
    : kind === 'notIn' || kind === 'no' ? t('ci.askOrg') : '');
  const named = $derived(kind !== 'old' && kind !== 'closed' && kind !== 'early' && kind !== 'offline' && kind !== 'error' && !!title);

  $effect(() => { overlay.title = t('cap.checkin'); overlay.icon = ScanQrCode; overlay.theme = 'dark'; });

  let wrap: HTMLDivElement;
  let scrim: HTMLDivElement;
  let gone = false;

  onMount(() => {
    const still = calm();
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: 'ease-out' });
    wrap.animate(still ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: 'scale(0.9)' }, { opacity: 1, transform: 'none' }],
      { duration: still ? 160 : 420, easing: 'cubic-bezier(.2,.9,.3,1.15)' });
    // the haptic with the check's stroke (it draws from 180 ms)
    const buzz = setTimeout(() => (ok ? haptic.ok() : kind === 'wait' ? haptic.soft() : haptic.error()), still ? 0 : 260);
    const chrome = hideChrome();
    return () => { clearTimeout(buzz); chrome(); };
  });

  function leave() {
    if (gone) return;
    gone = true;
    wrap.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: calm() ? 'none' : 'scale(0.96)' }], { duration: 200, easing: 'ease-in', fill: 'forwards' });
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, easing: 'ease-in', fill: 'forwards' }).onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="scrim veil" bind:this={scrim} style:--c={ok ? 'var(--success)' : kind === 'wait' ? 'var(--accent)' : 'var(--warning)'} onclick={() => close(overlay.id)} role="presentation"></div>
<div class="wrap" bind:this={wrap}>
  <div class="page">
    <div class="card" role="status" aria-live="polite" class:still={calm()}>
      <div class="mark">
        <span class="disc {ok ? 'ok' : kind === 'wait' ? 'wait' : 'bad'}" aria-hidden="true">
          <svg viewBox="0 0 52 52">
            {#if ok}<path d="M15 27 l7.5 7.5 L37.5 19" />
            {:else if kind === 'wait'}<path d="M26 15 v12 l7 5" />
            {:else}<path d="M26 15 v14 M26 36.5 v.5" />{/if}
          </svg>
        </span>
      </div>
      <h2 class="head">{head}</h2>
      {#if named}<p class="name clamp-2">{title}</p>{/if}
      {#if sub}<p class="sub">{sub}</p>{/if}
      {#if kind === 'wait' && guests}<p class="sub">{t('ci.noKbtu')}</p>{/if}
      {#if kind === 'wait' && onsign}
        <div class="act"><Button kind="primary" size="l" full lit onclick={() => { close(overlay.id); onsign(); }}>{t('ci.signIn')}</Button></div>
      {/if}
    </div>
  </div>
</div>

<style>
  .scrim {
    position: absolute; inset: 0; z-index: var(--z-sheet);
    /* the answer's colour as a soft light behind the mark, on the dark scrim of the app's full-screen overlays (MyQr) */
    background: rgba(3, 4, 10, 0.82);
  }
  .scrim::before { content: ''; position: absolute; inset: 0; opacity: 0.34; background: radial-gradient(60% 38% at 50% 44%, var(--c), transparent 72%); }
  :global(html.lowfx) .scrim { background: rgba(3, 4, 10, 0.94); -webkit-backdrop-filter: none; backdrop-filter: none; }
  .wrap { position: absolute; inset: 0; z-index: var(--z-sheet); pointer-events: none; display: flex; flex-direction: column; padding-bottom: var(--safe-bottom); }
  .page { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: none; display: flex; flex-direction: column; align-items: center;
    padding: calc(max(var(--top), var(--head-bottom)) + 8px) 24px 20px; }
  .page::-webkit-scrollbar { display: none; }
  .card { pointer-events: auto; width: 100%; max-width: 340px; margin-block: auto; /* centred while it fits, else from its own top */ display: flex; flex-direction: column; align-items: center; text-align: center; color: var(--on-accent); }

  .mark { position: relative; width: 104px; height: 104px; margin-bottom: 26px; display: grid; place-items: center; }
  .disc { width: 88px; height: 88px; border-radius: 50%; display: grid; place-items: center; color: var(--on-accent); }
  .ok { background: var(--success); }
  .wait { background: var(--accent); }
  .bad { background: var(--warning); color: rgb(40, 26, 0); }
  .disc svg { width: 100%; height: 100%; fill: none; stroke: currentColor; stroke-width: 4.4; stroke-linecap: round; stroke-linejoin: round; }
  .disc path { stroke-dasharray: 40; stroke-dashoffset: 40; animation: draw 380ms cubic-bezier(.65, 0, .35, 1) 240ms forwards; }
  .disc { animation: pop 460ms cubic-bezier(.2, .9, .3, 1.25) 120ms both; }
  .still .disc, .still .disc path { animation: none; stroke-dashoffset: 0; }

  .head { margin: 0; font: 700 var(--fs-t1)/1.15 var(--font-display); letter-spacing: -0.025em; text-wrap: balance; }
  .name { margin: 10px 0 0; font: 600 var(--fs-card)/1.3 var(--font-text); color: rgba(255, 255, 255, 0.86); }
  .sub { margin: 6px 0 0; font: 500 var(--fs-body)/1.35 var(--font-text); color: rgba(255, 255, 255, 0.58); text-wrap: balance; }
  .act { width: 100%; margin-top: 26px; }

  @keyframes pop { from { transform: scale(0.4); opacity: 0; } to { transform: none; opacity: 1; } }
  @keyframes draw { to { stroke-dashoffset: 0; } }
  @media (prefers-reduced-motion: reduce) { .disc, .disc path { animation: none; stroke-dashoffset: 0; } }
</style>
