<script module lang="ts">
  import type { EventCard, EventFull, Id } from '../../lib/api';
  // a receipt on its way outlives its sheet: opened again meanwhile, the new sheet waits on the same upload and alone
  // answers it (it offered an idle button for a second receipt, and the old one opened the ticket over it)
  const going = new Map<Id, Promise<EventCard>>(), owner = new Map<Id, object>();
</script>

<script lang="ts">
  // Paying for a seat: the money goes straight to the club by Kaspi, never through the app. "Going · N ₸"
  // holds the seat for 30 minutes; the receipt makes it a ticket at once (the organizer compares it with their Kaspi
  // history and can still reject it). The receipt comes as Kaspi's PDF or a screenshot, here or through the bot
  // (Kaspi → Share → Telegram → the bot): back in the app after that, both paths handle the result alike. A receipt
  // that looks wrong (the server's flags) keeps the ticket and says why at once, with another file to send in its place
  // until the organizer looks at it; the ticket opens this sheet for that too.
  // ponytail: no "Open Kaspi" button: Kaspi has no public link that opens a transfer, so the number is one tap to copy.
  import { copyText } from '../../ui/copy';
  import { onMount, untrack } from 'svelte';
  import Copy from '@lucide/svelte/icons/copy';
  import ReceiptIcon from '@lucide/svelte/icons/receipt';
  import { api, ApiErr } from '../../lib/api';
  import { close, overlays, say, type Overlay } from '../../lib/state/ui.svelte';
  import { cancelGoing, paidMeanwhile, refreshHold, rejoinGoing } from '../../lib/state/going';
  import { joinAfterSignup } from '../../lib/state/join.svelte';
  import { eventById, goingBusy, put } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money } from '../../lib/i18n/index.svelte';
  import { time, nowTs } from '../../lib/time';
  import { haptic, inTelegram, on, onAndroid } from '../../lib/tg';
  import { count } from '../../lib/stats';
  import { shrink, withoutGps } from '../../lib/photoFile';
  import { fmtPhone } from '../../lib/phone';
  import Sheet from '../../ui/Sheet.svelte';
  import Wallet from '@lucide/svelte/icons/wallet';
  import Button from '../../ui/Button.svelte';
  import TelegramMark from '../../ui/TelegramMark.svelte';
  import IconButton from '../../ui/IconButton.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';
  import { burst } from '../../ui/burst';

  const MAX_RECEIPT_BYTES = 30 * 1024 * 1024; // the paid receipt route's cap (receipt.MAX_UPLOAD_BYTES)
  // Android Telegram gives the chooser the first MIME type as its main filter. Some file providers hide PDFs that way.
  const receiptTypes = inTelegram && onAndroid ? undefined : 'image/*,application/pdf,.pdf,.heic,.heif';

  let { overlay, id }: { overlay: Overlay; id: Id } = $props();

  const e = $derived(eventById(id));
  let detail = $state<EventFull | null>(null);
  // always fresh, never the prefetched copy: the treasurer's name and phone come only with the seat held, and a copy
  // taken as the finger touched "Go" was asked before the hold
  $effect(() => {
    let active = true;
    api.event(id).then((x) => { if (active) detail = x; }).catch(() => {
      if (active && !overlay.closing && !detail) say(t('pay.detailsFailed'), 'warning_3d');
    });
    return () => { active = false; };
  });
  const until = $derived(e?.my?.holdUntil ?? null);
  let now = $state(nowTs());
  // the server's word closes the upload; the phone's clock only warns (a clock running ahead must not cost a paid seat)
  const cancelled = $derived(e?.status === 'cancelled');
  const gone = $derived(e?.my?.status === 'cancelled');
  const transfer = $derived(e?.status === 'published' && e.my?.status === 'hold');
  let heldHere = untrack(() => transfer);
  $effect(() => { if (transfer) heldHere = true; });
  const expired = $derived(gone || (e?.my?.status === 'hold' && until !== null && until < now));
  const doubt = $derived(e?.my?.status === 'going' ? (e.my.receiptFlags ?? []) : []);
  const uploadOnly = $derived(!!e?.guestList && e.my?.status === 'going' && e.my.receipt === 'none');
  let checkedUntil = $state<number | null>(null);
  $effect(() => {
    if (until === null || (e?.my?.status !== 'hold' && !uploadOnly) || busy || checkedUntil === until) return;
    // The server expires a hold once the current second is past its deadline.
    const deadline = until;
    const timer = setTimeout(() => { checkedUntil = deadline; now = nowTs(); void recheck(); }, Math.max(0, (deadline + 1 - nowTs()) * 1000));
    return () => clearTimeout(timer);
  });
  const phone = $derived(fmtPhone(detail?.payPhone ?? ''));

  const copy = () => copyText(phone, t('pay.copied')); // the number is selectable too

  let busy = $state(false);
  let checking = $state(false); // recheck() is reading: it says "paid" itself
  let picker = $state<HTMLInputElement>();
  function paid() {
    const team = e?.teamMax != null;
    haptic.ok(); burst(false, undefined, e?.emoji); say(t(team ? 'pay.doneTeam' : 'pay.done'), 'party_popper_3d'); // the ticket: a moment
    onward(true);
  }
  function onward(spoke = false) {
    const signedUp = heldHere && e?.my?.receipt === 'accepted';
    heldHere = false;
    close(overlay.id);
    // a team event: the next step is the team (the event page's block; the ticket is one tap away there)
    if (e?.teamMax == null) {
      if (signedUp) void joinAfterSignup(id, true);
      void sheets.ticket(id);
    } else {
      const opened = overlays.some((o) => !o.closing && o.stat === 'sheet.event' && o.props.id === id)
        ? Promise.resolve() : sheets.event(id);
      if (signedUp) {
        if (!spoke) say(t('pay.doneTeam'), 'party_popper_3d');
        void opened.then(() => joinAfterSignup(id));
      }
    }
  }
  $effect(() => {
    if (!busy && !checking && !overlay.closing && e?.status === 'published' && e.my?.status === 'going' && !uploadOnly && !doubt.length) onward();
  });
  function received(c: EventCard) {
    put(c);
    if (c.my?.receiptFlags?.length) haptic.warn(); // the sheet now says why
    else paid();
  }
  async function upload(ev: Event) {
    const el = ev.currentTarget as HTMLInputElement, file = el.files?.[0];
    el.value = '';
    if (!file || busy || gone || e?.status !== 'published') return;
    count('paid.file');
    // a PDF goes as it is (shrink can't draw it); a photo is checked after shrinking: only what is sent counts
    const body = file.type === 'application/pdf' || /\.pdf$/i.test(file.name) ? (file.size > MAX_RECEIPT_BYTES ? Promise.resolve(file) : withoutGps(file)) : shrink(file, 2400);
    const job = body.then((f) => {
      if (f.size > MAX_RECEIPT_BYTES) throw new ApiErr('bad_input', 'too_big');
      return api.uploadReceipt(id, f);
    });
    going.set(id, job);
    await settle(job);
  }
  async function settle(job: Promise<EventCard>) {
    busy = true;
    let closed = false;
    try {
      const c = await job;
      if (owner.get(id) !== me) return;
      count('paid.sent');
      received(c);
    } catch (x) {
      if (owner.get(id) !== me) return;
      // a seat on hold whose receipt landed though the reply was lost, or a resend of one that did: the ticket, not an
      // error (a ticket's "upload another" that failed keeps its error: its old receipt is still the one in force)
      const landed = eventById(id)?.my?.status === 'hold' || uploadOnly ? await paidMeanwhile(id, x) : null;
      if (owner.get(id) !== me) return;
      if (landed) { detail = landed; count('paid.sent'); received(landed); return; }
      count('paid.fail');
      haptic.error();
      const error = x instanceof ApiErr ? x : null;
      const key = error?.code === 'closed' ? 'pay.expired' : error?.code === 'rate_limited' ? 'pay.tooMany'
        : error?.message === 'too_big' || error?.status === 413 ? 'pay.fileBig' : error?.message === 'not_receipt' ? 'pay.notReceipt'
        : error?.code === 'bad_input' ? 'pay.fileBad' : 'common.error';
      say(t(key), 'warning_3d');
      closed = error?.code === 'closed';
    } finally { busy = false; if (going.get(id) === job) going.delete(id); }
    if (closed) void recheck(); // the hold is over on the server though the card says "hold": its word opens "Going again"
  }
  function release() { if (busy || !transfer) return; cancelGoing(id); close(overlay.id); }
  function again() {
    if (busy || !gone) return;
    rejoinGoing(id, () => sheets.pay(id));
    close(overlay.id);
  }
  function keep() { close(overlay.id); sheets.ticket(id); }

  // the receipt went to the bot while the app waited in the background: show its result on return, just like an upload
  async function recheck() {
    now = nowTs();
    if (busy || document.hidden) return;
    checking = true;
    try {
      const x = await refreshHold(id, () => {
        // An upload that overtook this read may fail too; check once it settles instead of losing the deadline.
        if (busy) { checkedUntil = null; return false; }
        return owner.get(id) === me;
      });
      if (!x) return;
      detail = x;
      if (x.my?.status === 'going' && x.my.receipt === 'accepted') { count('paid.bot'); received(x); }
    } catch { /* offline: the next return checks again */ } finally { checking = false; }
  }
  // the newest sheet for this event answers the upload; one closed before it lands still does if none came after
  const me = {};
  // svelte-ignore state_referenced_locally
  owner.set(id, me);
  onMount(() => {
    const was = going.get(id);
    if (was) void settle(was);
    document.addEventListener('visibilitychange', recheck);
    const off = on('activated', recheck);
    return () => { document.removeEventListener('visibilitychange', recheck); off(); };
  });
</script>

<Sheet {overlay} icon={Wallet} title={t('pay.title')} heading={doubt.length ? t('pay.doubtTitle') : t('pay.title')}>
  {#if cancelled}
    <Notice tone="danger" text={t('event.cancelledLong')} />
  {:else if gone}
    <Notice tone="danger" text={t(e?.my?.cancelReason === 'receipt_rejected' ? 'pay.rejected' : 'pay.expired')} />
  {:else if e && doubt.length}
    <div class="page">
      <p class="fs-body dim lead">{t('pay.doubtLead')}</p>
      {#each doubt as f (f)}<Notice tone="warning" text={f === 'recipient_mismatch' ? t('pay.flagTo', { name: detail?.payToName ?? '…' })
        : t(`rc.flag.${f}` as 'rc.flag.duplicate')} />{/each}
      <p class="fs-sub faint note">{t('pay.doubtNote')}</p>
    </div>
  {:else if uploadOnly && until}
    <div class="page">
      <Notice tone={until < now ? 'danger' : 'warning'} text={until < now ? t('pay.expired') : t('pay.until', { time: time(until) })} />
    </div>
  {:else if e && transfer}
    <div class="page">
      <div class="lead">
        <h2 class="fs-t1 num">{money(e.price ?? 0)}</h2>
        <p class="fs-sub dim ellipsis">{e.title}</p>
        <p class="fs-body dim txt">{t('pay.lead', { price: money(e.price ?? 0) })}</p>
      </div>
      <!-- the name and the number stay selectable: a copy by hand works when the clipboard doesn't -->
      <div class="selectable">
        <Group>
          <Row dense title={detail?.payToName ?? '…'} subtitle={t('pay.to')} />
          {#if phone}
            <Row dense title={phone} subtitle={t('pay.phone')}>{#snippet trailing()}<IconButton icon={Copy} kind="tinted" size="s" label={t('pay.copy')} onclick={copy} />{/snippet}</Row>
          {:else}
            <Row dense title="…" subtitle={t('pay.phone')} />
          {/if}
        </Group>
      </div>
      {#if expired}<Notice tone="danger" text={t('pay.expired')} />
      {:else if until}<Notice tone="warning" text={t('pay.until', { time: time(until) })} />{/if}
      <Notice tone="accent" icon={TelegramMark} text={t('pay.bot')} />
      <p class="fs-sub faint note">{t(e.teamMax ? 'pay.teamNote' : 'pay.note')}</p>
      <div class="rel"><Button kind="plain" size="m" disabled={busy} onclick={release}>{t('pay.release')}</Button></div>
    </div>
  {/if}

  {#snippet footer()}
    {#if gone && !cancelled}
      <Button kind="primary" size="l" full loading={busy || goingBusy.has(id)} onclick={again}>{t('pay.again')}</Button>
    {:else if e?.status === 'published' && (transfer || uploadOnly || doubt.length)}
      <!-- A fast phone clock may warn, but only the server can replace receipt upload with rejoining. -->
      <Button kind="primary" size="l" full loading={busy} onclick={() => picker?.click()}>{#snippet icon()}<ReceiptIcon size={18} />{/snippet}{doubt.length ? t('pay.another') : t('pay.upload')}</Button>
    {/if}
    {#if doubt.length}<div class="rel"><Button kind="plain" size="m" onclick={keep}>{t('pay.keep')}</Button></div>{/if}
    <input type="file" accept={receiptTypes} hidden bind:this={picker} onchange={upload} />
  {/snippet}
</Sheet>

<style>
  .page { display: flex; flex-direction: column; gap: var(--s-3); }
  .lead { padding: 0 var(--s-1); }
  .lead .txt { margin-top: var(--s-3); }
  .note { padding: 0 var(--s-4); }
  .rel { display: flex; justify-content: center; margin-top: var(--s-1); --plain-ink: var(--text-2); }
</style>
