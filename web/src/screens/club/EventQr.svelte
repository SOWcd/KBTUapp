<script lang="ts">
  import { telegramAppLink } from '../../lib/links';
  // A running check-in session's rotating QR full screen on the organizer's own phone (a roll call's, a club
  // meetup's; admin/BadgeQr.svelte's look). Closing leaves it running and keeps every mark. The code is the server's,
  // and each poll renews its lease (a minute): nothing showing it, it stops (server checkin.py).
  import { onMount } from 'svelte';
  import { api, ApiErr, type Id, type ScreenSession } from '../../lib/api';
  import { QR_TONE } from '../../lib/awards';
  import { removeOverlay, hideChrome, overlays, type Overlay } from '../../lib/state/ui.svelte';
  import { loadMe } from '../../lib/state/session.svelte';
  import { time } from '../../lib/time';
  import { t } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { keepAwake } from '../../lib/wake';
  import Qr from '../../ui/Qr.svelte';
  import '../../lib/qrnow'; // its code in the first frame (lib/qr.svelte.ts)
  import KbtuMark from '../../ui/KbtuMark.svelte';
  import QrCode from '@lucide/svelte/icons/qr-code';

  let { overlay, sess }: { overlay: Overlay; sess: Id } = $props();
  $effect(() => { overlay.title = t('cap.qr'); overlay.icon = QrCode; overlay.theme = 'dark'; });

  let q = $state<ScreenSession | null>(null), note = $state('');
  let timer: ReturnType<typeof setTimeout> | undefined, dead: ReturnType<typeof setTimeout> | undefined, gone = false;
  let epoch = 0, waited = false; // epoch: a poll started before a pause has nothing to say after it
  const covered = $derived([...overlays].reverse().find((o) => !o.closing)?.id !== overlay.id);
  const halt = () => { epoch++; clearTimeout(timer); };
  const out = $derived(q?.phase === 'out');
  const showing = $derived(!!q?.param && !covered);
  $effect(() => { if (showing) return keepAwake(); }); // a phone that dims and locks stops renewing the code
  const fetchQr = () => api.screenAct(sess, 'show');
  const poll = () => { if (covered) return; const at = epoch, sent = Date.now(); void fetchQr().then((r) => { if (at === epoch) got(r, sent); }, (e) => { if (at === epoch) stop(e); }); };
  // Under the scanner nothing shows this code, so nothing renews its lease; back on top, a fresh one at once
  $effect(() => { if (covered) { waited = true; halt(); } else if (waited) { waited = false; poll(); } });
  function got(r: ScreenSession, sent: number) {
    if (gone) return;
    if (q && r.done > q.done) haptic.soft();
    q = r; note = '';
    // no poll got through for the lease (counted from the asking: an answer may come late): the server takes this code no more, so it goes, and says why, instead of turning guests away
    clearTimeout(dead);
    if (!r.ended) dead = setTimeout(() => { if (q) q = { ...q, param: null }; note = sw('roll.offline'); }, sent + (r.ttl ?? 60) * 1000 - Date.now());
    if (!r.ended) timer = setTimeout(poll, Math.min(r.next, 3) * 1000 + 300); // the next code as the slot turns, the count meanwhile
  }
  // why the server refused: closed; else as before
  const why = (e: unknown) => e instanceof ApiErr && e.code === 'closed' ? sw('scr.closed') : t('common.error');
  function stop(e: unknown) {
    if (gone) return;
    const no = e instanceof ApiErr && (e.code === 'forbidden' || e.code === 'closed');
    if (!q || no) { clearTimeout(dead); q = null; note = why(e); if (e instanceof ApiErr && e.code === 'forbidden') void loadMe(true); return; } // (the capsule goes too)
    timer = setTimeout(poll, 3000); // a blip of the network: try again
  }
  let wrap: HTMLDivElement, scrim: HTMLDivElement;
  onMount(() => {
    const sent = Date.now();
    fetchQr().then((r) => got(r, sent), stop);
    haptic.soft();
    wrap.animate([{ opacity: 0, transform: 'translate3d(0,50px,0) scale(0.94)' }, { opacity: 1, transform: 'none' }], { duration: 420, easing: 'cubic-bezier(.2,.9,.25,1.1)' });
    scrim.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, easing: 'ease-out' });
    const chrome = hideChrome();
    return () => { chrome(); clearTimeout(timer); clearTimeout(dead); };
  });

  function leave() {
    if (gone) return;
    gone = true;
    clearTimeout(timer);
    wrap.animate([{ opacity: 1 }, { opacity: 0, transform: 'translate3d(0,40px,0) scale(0.96)' }], { duration: 220, easing: 'cubic-bezier(.4,0,1,1)', fill: 'forwards' });
    scrim.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 220, easing: 'ease-in', fill: 'forwards' }).onfinish = () => removeOverlay(overlay.id);
  }
  $effect(() => { if (overlay.closing) leave(); });
</script>

<div class="scrim" bind:this={scrim} role="presentation"></div>
<div class="wrap" bind:this={wrap}>
  <div class="page">
    {#if q}<b class="head">{q.title}</b>{/if}
    <div class="plate" class:off={!q?.param}>
      {#if q?.param}
        <Qr text={telegramAppLink(q.param)} tone={QR_TONE}><span class="appmark"><KbtuMark /></span></Qr><!-- a new code redraws in place: no blank frame -->
      {:else if q?.ended || note}
        <p class="note">{note || sw('scr.closed')}</p>
      {/if}
    </div>
    {#if q}
      {#if q.param}<p class="hint">{sw(out ? 'scr.outScan' : 'scr.scan')}</p>{/if}
      <p class="got"><b>{out ? q.departed : q.done}</b>{#if out} / {q.done}{:else if q.expected} / {q.expected}{/if} {sw(out ? 'scr.outDone' : 'scr.done')}</p>
      {#if q.last && !out}<p class="hint">{sw('scr.lastIn', { name: q.last.name, time: time(q.last.at) })}</p>{/if}
      {#if q.pending}<p class="hint">{sw('scr.joining', { n: q.pending })}</p>{/if}
    {/if}
  </div>
</div>

<style>
  .scrim { position: absolute; inset: 0; z-index: var(--z-sheet); background: rgba(3, 4, 10, 0.94); }
  .wrap { position: absolute; inset: 0; z-index: var(--z-sheet); display: flex; flex-direction: column; padding-bottom: var(--safe-bottom); pointer-events: none; }
  .page { flex: 1; min-height: 0; overflow-y: auto; scrollbar-width: none; display: flex; flex-direction: column; align-items: center;
    gap: var(--s-4); padding: calc(max(var(--top), var(--head-bottom)) + 8px) var(--s-4) var(--s-4); pointer-events: auto; }
  .page::-webkit-scrollbar { display: none; }
  /* in the middle while it fits; taller than the screen, it scrolls from its own top (centred, the top was past the scroll) */
  .page > :first-child { margin-top: auto; }
  .page > :last-child { margin-bottom: auto; }
  .head { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: white; font: 700 var(--fs-card)/1.2 var(--font-display); }
  /* as big as the phone allows: the whole width, or the height left by the lines around it */
  .plate { width: min(100%, 420px, calc(100dvh - 300px)); min-width: 200px; aspect-ratio: 1; padding: var(--s-4); border-radius: var(--r-l); background: white;
    box-shadow: 0 0 60px rgba(255, 255, 255, 0.18); }
  .plate.off { display: grid; place-items: center; background: rgba(255, 255, 255, 0.08); box-shadow: none; }
  .note { text-align: center; color: rgba(255, 255, 255, 0.8); font: 600 var(--fs-body)/1.3 var(--font-text); }
  .hint { max-width: 300px; text-align: center; color: rgba(255, 255, 255, 0.7); font: 500 var(--fs-sub)/1.35 var(--font-text); }
  .got { color: white; font: 700 var(--fs-body)/1.2 var(--font-text); font-variant-numeric: tabular-nums; }
</style>
