<script lang="ts">
  import { onMount } from 'svelte';
  import { api, ApiErr } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { loadSupport, supportWrite } from '../../lib/state/staffData';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { say } from '../../lib/state/ui.svelte';
  import { t, money, i18n } from '../../lib/i18n/index.svelte';
  import { haptic, on } from '../../lib/tg';
  import { shrink } from '../../lib/photoFile';
  import { sponsorMedal, tierLabel, tierName } from '../../lib/awards';
  import { dayMonth } from '../../lib/time';
  import Medal from '../../ui/Medal.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Award from '@lucide/svelte/icons/award';

  const mine = $derived(data.support);
  let busy = $state(false);
  let picker = $state<HTMLInputElement>();
  let choosing = $state(false);
  let switchKey = $state(0);
  const RECEIPT_CONSENT = 'dn2', PUBLIC_CONSENT = 'sp1', AMOUNT_CONSENT = 'sa1';
  const policy = () => ({ label: t('set.policy'), url: `${location.origin}/privacy?lang=${i18n.lang}` });

  onMount(() => {
    void loadSupport();
    const refresh = () => { if (!document.hidden) void loadSupport(); };
    document.addEventListener('visibilitychange', refresh);
    const off = on('activated', refresh);
    return () => { document.removeEventListener('visibilitychange', refresh); off(); };
  });

  async function attach() {
    if (busy || choosing) return;
    choosing = true;
    const agreed = await sheets.ask({ title: t('sp.attach'), text: t('sp.receiptConsent'), ok: t('sp.choose'), cancel: t('common.cancel'), link: policy() });
    choosing = false;
    if (agreed) picker?.click();
  }
  async function upload(e: Event) {
    const input = e.currentTarget as HTMLInputElement, file = input.files?.[0];
    input.value = '';
    if (!file || busy) return;
    if (file.size > 30 * 1024 * 1024) { say(t('ed.photoBig'), 'warning_3d'); return; }
    busy = true; supportWrite(true); haptic.tap();
    try {
      data.support = await api.donationReceipt(await shrink(file, 2400), RECEIPT_CONSENT);
      haptic.ok();
      say(t(data.support.receipts[0]?.status === 'confirmed' ? 'don.thanks' : 'sp.sent'), 'blue_heart_3d');
    } catch (error) {
      haptic.error();
      say(t(error instanceof ApiErr && error.code === 'rate_limited' ? 'sp.limit' : error instanceof ApiErr && error.code === 'bad_input' ? 'ed.photoBad' : 'common.error'), 'warning_3d');
    } finally { busy = false; supportWrite(false); }
  }
  // Shown by default, name and total (server donations.py): two quiet switches, no sheet. Hiding the name hides the
  // total too (the server does the same); the total shows only beside a name.
  async function publish(show: boolean, amount = false) {
    if (!mine || busy || choosing) return;
    const rev = mine.rev;
    const was = { show: mine.show, showAmount: mine.showAmount };
    if (amount) mine.showAmount = show;
    else { mine.show = show; if (!show) mine.showAmount = false; }
    busy = true; supportWrite(true); haptic.tap();
    data.sponsors = null;
    try { data.support = await (amount ? api.sponsorAmount(show, AMOUNT_CONSENT, rev) : api.sponsorConsent(show, PUBLIC_CONSENT, rev)); }
    catch { if (data.support) Object.assign(data.support, was); switchKey++; say(t('common.error'), 'warning_3d'); }
    finally { busy = false; supportWrite(false); }
  }
</script>

<div class="support">
  {#if mine}
    <!-- what I gave and the medal's four levels, each with its sum: mine in metal, the ones ahead grey -->
    <div>
      <section class="sum">
        <header><h2>{t('sp.total', { amount: money(mine.total) })}</h2>{#if mine.tier}<span>{t('ach.sponsor.name')} · {tierName(sponsorMedal(mine.tier))}</span>{/if}</header>
        <ol>
          {#each mine.thresholds as amount, i (amount)}
            <li class:ahead={i >= mine.tier}><span class="art" role="img" aria-label={tierLabel(i + 1, mine.thresholds.length)}><Medal a={sponsorMedal(i + 1)} size={52} /></span><small>{money(amount)}</small></li>
          {/each}
        </ol>
      </section>
      <p class="fs-sub faint foot">{mine.tier ? `${t(mine.showAmount ? 'sp.amountShown' : 'sp.private')}. ` : ''}{t('sp.tiers', { rate: money(mine.starRate) })}</p>
    </div>
  {/if}
  {#if session.donate}
    <Button kind="secondary" full loading={busy} disabled={choosing || mine?.receiptConsent !== RECEIPT_CONSENT} onclick={attach}>{t('sp.attach')}</Button>
    <input hidden type="file" accept="image/*,application/pdf" bind:this={picker} onchange={upload} />
    <p class="fs-sub faint">{t('sp.receiptHint')}</p>
  {/if}
  {#if mine?.receipts.length}
    <Group caption={t('sp.receipts')}>
      {#each mine.receipts as r (r.id)}
        <Row title={t(`sp.${r.status}`)} subtitle={dayMonth(r.at)} value={r.amount ? money(r.amount) : undefined} />
      {/each}
    </Group>
  {/if}
  {#if mine?.tier}
    {#key switchKey}<Group footnote={t(mine.show ? 'sp.amountHint' : 'sp.publicHint')}>
      <Row title={t('sp.public')} accessory="switch" checked={mine.show} disabled={busy || choosing || (!mine.show && mine.version !== PUBLIC_CONSENT)} onchange={(on) => publish(on)} />
      {#if mine.show}<Row title={t('sp.amount')} accessory="switch" checked={mine.showAmount} disabled={busy || choosing || (!mine.showAmount && mine.amountVersion !== AMOUNT_CONSENT)} onchange={(on) => publish(on, true)} />{/if}
    </Group>{/key}
  {/if}
  <Group><Row icon={Award} title={t('cr.title')} value={data.sponsors?.length ? String(data.sponsors.length) : undefined} accessory="chevron" onclick={() => { haptic.tap(); sheets.credits('support'); }} /></Group>
</div>

<style>
  .support { display: flex; flex-direction: column; gap: var(--s-5); width: 100%; text-align: start; }
  .sum { padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  .sum header { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--s-1) var(--s-3); }
  .sum h2 { font: 600 var(--fs-row)/1.25 var(--font-text); font-variant-numeric: tabular-nums; }
  .sum header span { font: var(--type-sub); color: var(--text-2); }
  .sum ol { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s-1); margin: var(--s-4) 0 0; padding: 0; list-style: none; }
  .sum li { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); }
  .sum small { font: 600 var(--fs-cap)/1.2 var(--font-text); font-variant-numeric: tabular-nums; text-align: center; }
  .art { display: inline-flex; }
  .ahead .art { filter: grayscale(1); opacity: 0.4; }
  .ahead small { color: var(--text-2); }
  .foot { margin: var(--s-2) var(--s-4) 0; }
</style>
