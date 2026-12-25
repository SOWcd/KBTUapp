<script lang="ts">
  // The ticket: a pass of dark glass, the same for every club and in both themes, with the entry QR (KBTU<code>).
  // Opens from the event sheet, Profile → Me, the live capsule and t.me links (tk_<id>).
  // Telegram's Back or a tap outside dismisses it. A slight 3D tilt follows the phone, and it leans toward a pressing
  // finger, like a card in Wallet.
  // On top the event's own cover: a wide one fills the band, a tall or square one stands whole over its frosted copy;
  // with none the ticket opens on the club's mark and the title, no drawn scene in its place. Words never lie on the
  // picture. The colour is the cover's and one faint light of the event's own. The club is named once, its logo shown
  // once, so the QR has no mark in its middle: near-black dots on a white plate, every module there.
  import type { Id } from '../../lib/api';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { data, eventById, eventDetails, toggleGoing, goingPending, confirmationPending, declineInvite, askDm } from '../../lib/state/data.svelte';
  import WifiOff from '@lucide/svelte/icons/wifi-off';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money } from '../../lib/i18n/index.svelte';
  import EventPlace from '../../ui/EventPlace.svelte';
  import Ticket from '@lucide/svelte/icons/ticket';
  import { relDay, time, nowTs, multiDay, daySpan } from '../../lib/time';
  import { inApp } from '../../lib/native';
  import { openLink } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { calendarUrl } from '../../lib/calendar';
  import { endOf } from '../../lib/eventTime';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import Receipt from '@lucide/svelte/icons/receipt';
  import Bell from '@lucide/svelte/icons/bell';
  import { glass } from '../../ui/glass';
  import { passMotion, press, release } from '../../ui/pass.svelte';
  import Qr from '../../ui/Qr.svelte';
  import '../../lib/qrnow'; // its code in the first frame (lib/qr.svelte.ts)
  import OrgLogo from '../../ui/OrgLogo.svelte';
  import { coverFor, focusPos } from '../../lib/photo';
  import { keepAwake } from '../../lib/wake';
  import { nameOf } from '../../lib/short';
  import { onMount } from 'svelte';
  import { wrapTab } from '../../ui/tabWrap';

  let { overlay, id }: { overlay: Overlay; id: Id } = $props();

  const e = $derived(eventById(id));
  $effect(() => { overlay.title = t('cap.ticket'); overlay.icon = Ticket; overlay.theme = 'dark'; }); // the capsule, dark as the scrim
  const my = $derived(e?.my);
  const addReceipt = $derived(!!e?.guestList && !!my?.holdUntil && my.holdUntil >= nowTs() && my.receipt === 'none');
  const pending = $derived(goingPending.has(id));
  const valid = $derived(!!e && e.status !== 'cancelled' && my?.status === 'going' && !!my.ticketCode);
  // no ticket of mine here (the entrance's QR, an old link): the event instead, its sign-up or sign-in
  $effect(() => { if (e && !overlay.closing && !pending && !valid && (!my?.ticketCode || my.status === 'cancelled')) { close(overlay.id); sheets.event(id); } });
  const started = $derived(!!e && e.startsAt <= nowTs());
  const st = $derived(session.me?.student);
  const holder = $derived(st ? `${st.lastName} ${st.firstName}` : session.me?.name ?? '');
  const when = $derived(!e ? '' : multiDay(e.startsAt, e.endsAt) ? daySpan(e.startsAt, e.endsAt) : relDay(e.startsAt) + ', ' + time(e.startsAt));
  const cover = $derived(coverFor(e?.cover, 'card') ?? e?.video?.poster ?? null);
  let lost = $state<string>(); // a cover that didn't load (offline at the door): the ticket as with none
  const pic = $derived(cover && cover.url !== lost ? cover : null);
  const tall = $derived(!!pic && pic.w < pic.h * 1.3);

  let wrap: HTMLDivElement;
  let scrim: HTMLDivElement;
  passMotion(() => overlay, () => ({ wrap, scrim }));
  // keyboard and screen readers, as in a Sheet: focus onto the pass as it opens, Tab kept in it, back to the opener after
  onMount(() => { void eventDetails(id).catch(() => {}); }); // moved or cancelled since the list was read: the pass says so
  onMount(() => {
    const from = document.activeElement as HTMLElement | null, sleep = keepAwake(), keep = (ev: KeyboardEvent) => wrapTab(ev, wrap);
    wrap.addEventListener('keydown', keep);
    requestAnimationFrame(() => { if (wrap.isConnected && !wrap.contains(document.activeElement)) wrap.focus({ preventScroll: true }); });
    return () => { sleep(); wrap.removeEventListener('keydown', keep); if (from?.isConnected && !from.matches('input, textarea, [contenteditable]')) from.focus({ preventScroll: true }); };
  });

  async function cancelReg() {
    if (pending) return;
    if (e?.meeting) { // a club meeting: "can't make it" says why
      const why = await sheets.askText({ title: t('meet.whyTitle'), text: t('meet.whyText'), ok: t('meet.send'), cancel: t('common.cancel'),
        placeholder: t('meet.whyPh'), max: 140 });
      if (why) declineInvite(id, why);
    } else if (await sheets.ask({ title: t('tk.cancelAsk'), text: t('tk.cancelText'), ok: t('tk.cancelGo'), cancel: t('tk.keep'), danger: true })) toggleGoing(id);
  }
</script>

<div class="scrim veil" bind:this={scrim} onclick={() => close(overlay.id)} role="presentation"></div>
<div class="wrap theme-dark" bind:this={wrap} role="dialog" aria-modal="true" aria-label={t('event.ticket')} tabindex="-1">
  <div class="page">
  {#if e}
    <div class="stage">
      <div class="pass" style:--tint={e.color ?? e.tint} use:glass role="group" aria-label={t('event.ticket')}
           onpointerdown={press} onpointerup={release} onpointercancel={release} onpointerleave={release}>
        <div class="main">
          {#if pic}
            <div class="art" class:tall>
              {#if tall}<img class="back" src={pic.thumb} alt="" draggable="false" />{/if}
              <img class="pic" src={pic.url} alt="" draggable="false" decoding="async" style:object-position={focusPos(pic)} onerror={() => (lost = pic?.url)} />
            </div>
          {/if}
          <div class="body">
            <button class="head" onclick={() => sheets.event(id)}>
              <span class="org"><OrgLogo org={e.org} size={28} /><span class="ellipsis">{nameOf(e.org)}</span></span>
              <span class="ttl clamp-2">{e.title}</span>
            </button>
            <div class="facts">
              {#if valid && !started}
                <button class="fact" onclick={() => { count('do.calendar'); openLink(calendarUrl(e)); }}><i>{t('tk.when')}<CalendarPlus size={14} role="img" aria-label={t('tk.calendar')} /></i><b>{when}</b></button>
              {:else}<div class="fact"><i>{t('tk.when')}</i><b>{when}</b></div>{/if}
              <div class="fact"><i>{t('tk.where')}</i><b><EventPlace {e} />{e.price ? ' · ' + (e.my?.free ? t('event.freeMine') : money(e.price)) : ''}</b></div>
            </div>
          </div>
        </div>
        <i class="perf" aria-hidden="true"></i>
        <!-- the stub: torn off at the notches along the perforation -->
        <div class="stub">
          {#if confirmationPending(id)}
            <p class="void" role="status">{t('tk.confirmPending')}</p>
          {:else if valid && my?.ticketCode}
            <div class="qrbox" class:used={!!my.checkedInAt}>
              <Qr text={'KBTU' + my.ticketCode} minVersion={2} />
              {#if my.checkedInAt}<span class="stamp">✓ {t('tk.checkedIn', { time: time(my.checkedInAt) })}</span>{/if}
            </div>
            <div class="facts foot">
              <div class="fact"><i>{t('tk.holder')}</i><b class="ellipsis">{holder}</b></div>
              <div class="fact code"><i>{t('tk.code')}</i><b class="num">{my.ticketCode.replace(/^(\w{2})(\w{2})$/, '$1 $2')}</b></div>
            </div>
          {:else if pending}
            <p class="void" role="status">{t('tk.loading')}</p>
          {:else}
            <p class="void">{e.status === 'cancelled' ? t('event.cancelledLong') : t('tk.none')}</p>
          {/if}
        </div>
      </div>
    </div>

    {#if valid && !my?.checkedInAt}<p class="hint">{#if data.offline}<span class="off"><WifiOff size={13} />{t('tk.offline')}</span>{/if}{t('tk.hint')}</p>{/if}
    <!-- the receipt looks wrong: why, and another file in its place, in the pay sheet -->
    {#if valid && my?.receiptFlags?.length}<button class="pill glass glass-pill doubt" use:glass onclick={() => { close(overlay.id); sheets.pay(id); }}><TriangleAlert size={17} />{t('tk.receiptDoubt')}</button>
    {:else if valid && addReceipt}<button class="pill glass glass-pill" use:glass onclick={() => { close(overlay.id); sheets.pay(id); }}><Receipt size={17} />{t('pay.upload')}</button>{/if}
    <!-- the bot may not write yet (the iPhone app has its own notifications): no reminders, no ticket in the chat -->
    {#if valid && !started && session.me && !session.me.canDm && !session.me.demo && !inApp}<button class="pill glass glass-pill" use:glass onclick={() => askDm(id, true)}><Bell size={17} />{t('tk.dmOn')}</button>{/if}
    {#if valid && (!started || (e.lateSignup && !my?.checkedInAt && endOf(e) > nowTs()))}<!-- late sign-up: one may step out until the end -->
      <button class="cancel" disabled={pending} onclick={cancelReg}>{t('event.cancelReg')}</button>
    {/if}
  {/if}
  </div>
</div>

<style>
  /* the blur turns whatever is underneath (usually the event sheet's text) into soft colour */
  .scrim {
    position: absolute; inset: 0; z-index: var(--z-sheet); background: var(--ticket-scrim);
  }
  :global(html.lowfx) .scrim { background: var(--ticket-scrim-solid); }
  .wrap { position: absolute; inset: 0; z-index: var(--z-sheet); pointer-events: none; display: flex; flex-direction: column; padding-bottom: var(--safe-bottom); }
  .wrap:focus { outline: none; }
  /* the content scrolls in a box that ends above the home bar: a long text or a short phone never puts a
     button under it; it fades out above it. Taps on its empty space still reach the scrim (closes) */
  .page { flex: 1; min-height: 0; overflow-x: hidden; overflow-y: auto; scrollbar-width: none; pointer-events: none; display: flex; flex-direction: column; align-items: center;
    gap: 8px; padding: calc(max(var(--top), var(--head-bottom)) + 8px) 20px 20px; /* below the capsule even where Telegram reports no header */
    -webkit-mask-image: linear-gradient(black calc(100% - 20px), transparent); mask-image: linear-gradient(black calc(100% - 20px), transparent); }
  .page::-webkit-scrollbar { display: none; }
  .page > :global(*) { pointer-events: auto; }
  .page > :global(:first-child) { margin-top: auto; }
  .page > :global(:last-child) { margin-bottom: auto; }
  .stage { perspective: 900px; }

  /* the ticket: the main part over the stub, one drawn glass (the scrim behind is blurred once, no filter of its own).
     Each part is cut by its own mask, a real hole at each end of the perforation, and the hairline follows the cut. No
     shadow: a box's shadow knows nothing of the holes and darkened them */
  .pass {
    --r: 26px; --notch: 11px;
    position: relative; width: min(340px, calc(100vw - 40px)); color: white;
    transform: rotateX(calc(var(--gy, 0) * -7deg + var(--py, 0) * 5deg)) rotateY(calc(var(--gx, 0) * 9deg - var(--px, 0) * 5deg)) scale(var(--ps, 1));
    transition: transform 160ms ease-out;
    touch-action: manipulation;
  }
  .main, .stub { position: relative; overflow: hidden; isolation: isolate; border: 1px solid var(--ticket-line);
    --ring: transparent var(--notch), var(--ticket-line) calc(var(--notch) + 0.5px) calc(var(--notch) + 1px), transparent calc(var(--notch) + 1.5px);
    --hole: transparent var(--notch), black calc(var(--notch) + 0.5px);
    background: radial-gradient(circle at 0 var(--cut), var(--ring)), radial-gradient(circle at 100% var(--cut), var(--ring)), var(--ticket-glass); background-origin: border-box;
    -webkit-mask: radial-gradient(circle at 0 var(--cut), var(--hole)) left / 51% 100% no-repeat, radial-gradient(circle at 100% var(--cut), var(--hole)) right / 51% 100% no-repeat;
    mask: radial-gradient(circle at 0 var(--cut), var(--hole)) left / 51% 100% no-repeat, radial-gradient(circle at 100% var(--cut), var(--hole)) right / 51% 100% no-repeat; }
  .main { --cut: 100%; border-bottom: 0; border-radius: var(--r) var(--r) 0 0; }
  .stub { --cut: 0; border-top: 0; padding: 18px 18px 14px; border-radius: 0 0 var(--r) var(--r); }
  /* the perforation, on the seam itself and over both parts: `round` fits a whole number of dots, none cut in half */
  .perf { position: absolute; z-index: 2; left: calc(var(--notch) + 9px); right: calc(var(--notch) + 9px); height: 4px; margin-top: -2px;
    background: radial-gradient(circle, var(--ticket-dot) 1.4px, transparent 1.9px) 0 0 / 9px 4px round; }
  /* a sheen across both parts that slides with the tilt (the badge's) */
  .main::after, .stub::after { content: ''; position: absolute; top: 0; bottom: 0; left: 0; width: 260%; opacity: 0.45; pointer-events: none;
    background: var(--pass-sheen);
    transform: translateX(calc(-30.769% - var(--gx, 0) * 27.692%)); }

  /* the event's cover: a wide one fills the band; a tall one whole, over its own copy frosted once */
  .art { position: relative; height: clamp(104px, 16vh, 148px); overflow: hidden; background: var(--media); }
  .art img { display: block; width: 100%; height: 100%; object-fit: cover; }
  .art .back { position: absolute; inset: 0; filter: var(--media-frost); transform: scale(1.3); }
  .art.tall .pic { position: relative; width: auto; max-width: 80%; height: calc(100% - 24px); margin: 12px auto; border-radius: var(--r-s); box-shadow: var(--media-lift); }

  .body { position: relative; padding: 16px 18px 18px; }
  /* the event's colour: a faint light from the corner, inside the glass */
  .body::before { content: ''; position: absolute; inset: 0; z-index: -1; opacity: 0.3; pointer-events: none;
    background: radial-gradient(90% 100% at 0% 0%, var(--tint), transparent 75%); }
  .head { display: flex; flex-direction: column; gap: 10px; width: 100%; text-align: left; }
  .org { display: flex; align-items: center; gap: 8px; max-width: 100%; min-width: 0; font: 600 var(--fs-sub)/1.3 var(--font-text); color: var(--ticket-text-2); }
  .ttl { font: 700 var(--fs-sec)/1.16 var(--font-display); letter-spacing: -0.025em; overflow-wrap: break-word; }

  .facts { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 14px; }
  .fact { display: flex; flex-direction: column; min-width: 0; text-align: left; }
  button.fact { min-height: 44px; }
  .fact i { display: flex; align-items: center; gap: 5px; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--ticket-text-2); }
  .fact b { font: 600 var(--fs-body)/1.3 var(--font-text); line-height: max(24px, 1.3em); } /* the place's tap line is 24px: the two values stand on one line */
  .code { text-align: right; }
  .code i { justify-content: flex-end; }
  .code b { letter-spacing: 0.08em; }

  /* the QR on its white plate, above the sheen; the padding is the code's quiet zone against the dark glass */
  .qrbox { position: relative; z-index: 1; width: min(256px, 100%); margin: 0 auto; padding: 22px; border-radius: var(--r-l); background: white; }
  .qrbox.used :global(.qr) { opacity: 0.25; }
  .stamp {
    position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); width: max-content; max-width: calc(100% - 16px); text-align: center;
    padding: 10px 16px; border-radius: var(--r-full); color: #13884A; background: white; border: 1.5px solid currentColor;
    font: 700 var(--fs-body)/1 var(--font-text);
  }
  .void { padding: 22px 0 8px; text-align: center; font: 600 var(--fs-body)/1.35 var(--font-text); color: var(--ticket-text-2); }
  @media (max-width: 359px) { .body, .stub { padding-left: 16px; padding-right: 16px; } .ttl { font-size: var(--fs-t3); } }
  /* a short phone: the whole code is on the screen as the ticket opens, nothing to scroll at the door */
  @media (max-height: 640px) { .art { height: 72px; } .art.tall .pic { height: calc(100% - 12px); margin: 6px auto; } .body { padding-top: 12px; padding-bottom: 12px; }
    .head { gap: 6px; } .facts { margin-top: 8px; } .stub { padding-top: 14px; } .qrbox { width: 204px; padding: 18px; } }

  .hint { margin-top: 6px; font: 500 var(--fs-sub)/1.3 var(--font-text); color: var(--ticket-text-2); }
  /* the code is the kept copy (no network): said quietly, before the hint, on the scrim's own dark in both themes */
  .off { display: inline-flex; align-items: center; gap: 4px; margin-inline-end: 8px; padding: 3px 9px; border-radius: var(--r-full);
    background: rgba(255, 255, 255, 0.12); color: white; vertical-align: 1px; }
  .pill { position: relative; flex: none; display: inline-flex; align-items: center; gap: 8px; min-height: 44px; padding: 6px 24px; border-radius: var(--r-full); color: #fff; font: 600 var(--fs-body)/1 var(--font-text); background-color: var(--pass-control-fill); }
  .pill:active { transform: scale(0.96); }
  /* the way out is there, but it is not what the ticket is for: plain words, the question after it is the loud one */
  .cancel { min-height: 44px; padding: 0 16px; font: 500 var(--fs-sub)/1 var(--font-text); color: var(--ticket-text-2); }
  .cancel:active { opacity: 0.65; }
  .doubt { min-height: 40px; padding: 6px 18px; color: #FFD27A; background-color: rgba(255, 176, 32, 0.18); font-size: 14px; }
</style>
