<script lang="ts">
  // One receipt of a paid event, for the club's Head+: what the student sent and what was read off it, to
  // compare with the club's Kaspi history. "Reject": the organizer picks why (a fixed list), the ticket stops working,
  // the seat goes to the waitlist and the bot names the reason to the student (money goes back outside the app). One
  // the app didn't check can be passed; one it did (`auto`) can still be rejected.
  import { onDestroy } from 'svelte';
  import { api, type AttendeeReceipt, type RejectWhy } from '../../lib/api';
  import { menu } from '../../ui/menu';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { studioChanged } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, money } from '../../lib/i18n/index.svelte';
  import { ago, whenLine } from '../../lib/time';
  import { haptic } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Receipt from '@lucide/svelte/icons/receipt';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';

  let { overlay, receipt, name, ondone }: { overlay: Overlay; receipt: AttendeeReceipt; name: string; ondone?: () => void } = $props();

  const image = $derived(api.receiptImage(receipt.id));
  onDestroy(() => { void image.then((src) => URL.revokeObjectURL(src)).catch(() => {}); });
  const flagged = $derived(receipt.flags.length > 0 && !receipt.reviewed);

  let busy = $state('');
  const WHY: RejectWhy[] = ['short', 'other_event', 'used', 'unclear'];
  async function review(reject: boolean, why?: RejectWhy) {
    if (reject && !(await sheets.ask({ title: t('rc.rejectAsk', { name }), text: t('rc.rejectText'), ok: t('rc.reject'), cancel: t('common.cancel'), danger: true }))) return;
    busy = reject ? 'no' : 'ok';
    try {
      await api.reviewReceipt(receipt.id, reject, why);
      haptic.ok(); say(reject ? t('rc.rejected') : t('rc.passed'), reject ? 'waving_hand_3d_default' : 'raising_hands_3d_default');
      ondone?.(); studioChanged(); // the event's and Studio's counts too
      close(overlay.id);
    } catch { haptic.error(); say(t('common.error'), 'warning_3d'); }
    finally { busy = ''; }
  }
</script>

<Sheet {overlay} icon={Receipt} tall title={t('rc.title')}>
  <h2 class="t-h2 hd">{name}</h2>
  <p class="t-foot ttl">{t('rc.title')} · {ago(receipt.at)}{#if receipt.reviewed} · {t(receipt.auto ? 'rc.auto' : 'rc.passed')}{/if}</p>
  {#if flagged}{#each receipt.flags as f (f)}<Notice tone={f === 'spot' || f === 'partial' ? 'neutral' : 'warning'} text={f === 'recipient_mismatch'
    ? t('rc.flag.recipient_mismatch', { name: receipt.recipient ?? '' }) : t(`rc.flag.${f}` as 'rc.flag.duplicate')} />{/each}{/if}
  {#if receipt.amount || receipt.recipient || receipt.sender || receipt.paidAt}
    <Group>
      {#if receipt.amount}<Row title={t('rc.amount')} value={money(receipt.amount)} />{/if}
      {#if receipt.recipient}<Row title={t('rc.recipient')} value={receipt.recipient} />{/if}<!-- a namesake payee shows without the picture -->
      {#if receipt.sender}<Row title={t('rc.sender')} value={receipt.sender} />{/if}
      {#if receipt.paidAt}<Row title={t('rc.paidAt')} value={whenLine(receipt.paidAt)} />{/if}
      {#if receipt.no}<Row title={t('rc.no')}>{#snippet detail()}<span class="no num selectable">{receipt.no}</span>{/snippet}</Row>{/if}
    </Group>
  {/if}
  <p class="t-foot hint">{t('rc.compare')}</p>
  <div class="img surface">
    {#await image}<span class="wait"></span>{:then src}<img {src} alt={t('rc.title')} />{:catch}<p class="t-foot">{t('common.error')}</p>{/await}
  </div>

  {#snippet footer()}
    <div class="acts btns">
      {#if !receipt.reviewed}<Button kind="secondary" size="l" full loading={busy === 'ok'} onclick={() => review(false)}>{t('rc.ok')}</Button>{/if}
      <Button kind="destructive" size="l" full loading={busy === 'no'} onclick={(e) => menu(e.currentTarget as Element, WHY.map((w) => ({ label: t(`rc.why.${w}`), onselect: () => review(true, w) })))}>{t('rc.reject')}</Button>
    </div>
  {/snippet}
</Sheet>

<style>
  .hd { margin: 4px 0 2px; }
  .ttl ~ :global(.ntc), .ttl ~ :global(.grp) { margin-top: var(--s-3); }
  .no { color: var(--text-3); font: 450 var(--fs-body)/1.3 var(--font-text); letter-spacing: 0.01em; overflow-wrap: anywhere; }
  .num { font-variant-numeric: tabular-nums; }
  .hint { margin: var(--s-3) var(--s-1); }
  .img { display: flex; align-items: center; justify-content: center; min-height: 240px; padding: 6px; overflow: hidden; }
  .img img { display: block; max-width: 100%; height: auto; border-radius: var(--r-m); }
  .wait { width: 28px; height: 28px; border-radius: 50%; border: 3px solid var(--line-2); border-top-color: var(--text); animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .acts { display: flex; gap: var(--s-2); }
</style>
