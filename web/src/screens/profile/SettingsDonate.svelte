<script lang="ts">
  import { onDestroy } from 'svelte';
  import Copy from '@lucide/svelte/icons/copy';
  import Check from '@lucide/svelte/icons/check';
  import Star from '@lucide/svelte/icons/star';
  import { copyText } from '../../ui/copy';
  import { fitTitle } from '../../ui/title';
  import Emoji from '../../ui/Emoji.svelte';
  import { session, loadMe } from '../../lib/state/session.svelte';
  import { data } from '../../lib/state/data.svelte';
  import { loadMyCard } from '../../lib/state/lists';
  import { loadSupport } from '../../lib/state/staffData';
  import { api } from '../../lib/api';
  import { say } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { canStars, haptic, openInvoice, openLink } from '../../lib/tg';
  import { fmtPhone } from '../../lib/phone';
  import SupportMedal from './SupportMedal.svelte';

  // Support stays voluntary. Confirmed payments contribute to the private total and sponsor medal.
  const donate = $derived(session.donate ? fmtPhone(session.donate) : '');
  let paymentTimer: ReturnType<typeof setTimeout> | undefined;
  let live = true;
  onDestroy(() => { live = false; clearTimeout(paymentTimer); });
  async function paymentArrived(before: number, tries = 0) {
    if (!live) return;
    await loadSupport();
    if (!live) return;
    if ((data.support?.total ?? 0) > before) { void loadMyCard(); void loadMe(); }
    else if (tries < 10) paymentTimer = setTimeout(() => { void paymentArrived(before, tries + 1); }, 1500);
  }
  // a transfer inside one bank is free, so the page lists every bank the number has (the same number in
  // each); a tap copies it and opens that bank's app (the app itself, not its store page). Each link is the
  // bank's own universal / app link, checked in its apple-app-site-association and assetlinks.json: the bank's
  // domain or its AppsFlyer OneLink, which falls back to the bank's store page when the app isn't installed (Forte's
  // falls to a 404 on its site, Kaspi's and Halyk's to the site). On an iPhone it falls to the bank's site (af_ios_url):
  // the home-screen app opens links in a sheet, and the App Store left that sheet blank over the app. It opens the app's home only: never a transfer link
  // with a number or an amount (Telegram's rules), and nothing of ours is in it.
  const BANKS = [['kaspi', 'Kaspi', 'https://kaspi.kz/'], ['halyk', 'Halyk', 'https://homebank.kz/'],
    ['freedom', 'Freedom', 'https://freedombank.onelink.me/PcDG/?af_ios_url=https://bankffin.kz/'], ['forte', 'Forte', 'https://forte.kz/app/'],
    ['bereke', 'Bereke', 'https://berekebank.onelink.me/lyyx/?af_ios_url=https://berekebank.kz/'], ['bcc', 'BCC', 'https://bcc-kz.onelink.me/DHqP/?af_ios_url=https://www.bcc.kz/'],
    ['homecredit', 'Home Credit', 'https://homekz.onelink.me/vrwF/?af_ios_url=https://home.kz/'], ['alatau', 'Alatau', 'https://app.alataucitybank.kz/sFFz/?af_ios_url=https://alataucitybank.kz/']] as const;
  // Telegram Stars beside the banks: the server makes the invoice, Telegram's own window confirms it.
  // Cancelled or failed: nothing to say. An old client has no such row (canStars).
  const stars = canStars();
  let giving = $state<number | null>(null); // lit in the tap's own frame, until Telegram's window closes
  let own = $state('');
  const ownStars = $derived(+own >= 1 && +own <= 10000 ? +own : 0);
  async function give(n: number) {
    giving = n;
    try {
      const before = data.support?.total ?? 0;
      const { url } = await api.starsInvoice(n);
      openInvoice(url, (status) => {
        giving = null;
        if (status === 'paid') { haptic.ok(); own = ''; say(t('don.thanks'), 'blue_heart_3d'); void paymentArrived(before); }
      });
    } catch { giving = null; haptic.error(); say(t('common.error'), 'warning_3d'); }
  }
  async function toBank(url: string) {
    await copyDonate();
    openLink(url);
  }
  let copied = $state(false);
  let copiedT: ReturnType<typeof setTimeout> | undefined;
  $effect(() => () => clearTimeout(copiedT));
  async function copyDonate() {
    // the plain digits ("+77001234567"): Kaspi's search takes it as is
    if (!(await copyText(session.donate, t('pay.copied')))) return; // the number is selectable too
    copied = true; clearTimeout(copiedT); copiedT = setTimeout(() => (copied = false), 2000);
  }
</script>

    <!-- one centred column, the title once; the number in one card with its copy as a plain line under
         it; the banks on the page itself; "not a purchase" and "never in DMs" as quiet lines -->
    <div class="don">
      <Emoji name="blue_heart_3d" size={56} />
      <h1 class="don-h" use:fitTitle>{t('set.donate')}</h1>
      <p class="fs-body dim">{t('don.text')}</p>
      <span class="pill">{t('don.head')}</span>
      {#if donate}<div class="num-card">
        <small class="fs-sub faint">{t('don.bank')}</small>
        <b class="num selectable">{donate}</b>
        <button class={['cp', { on: copied }]} onclick={copyDonate}>
          {#if copied}<Check size={17} strokeWidth={2.4} />{t('pay.copied')}{:else}<Copy size={17} strokeWidth={2.2} />{t('pay.copy')}{/if}
        </button>
      </div>
      <p class="fs-sub faint banks-h">{t('don.banks')}</p>
      <div class="banks">
        {#each BANKS as [id, name, url] (id)}
          <button class="bank" onclick={() => { haptic.tap(); void toBank(url); }}><img src="banks/{id}.webp" alt="" width="46" height="46" /><small>{name}</small></button>
        {/each}
      </div>
      {/if}
      {#if stars}
        <p class="fs-sub faint banks-h">{t('don.stars')}</p>
        <p class="fs-sub dim">{t('sp.starsData')}</p>
        <form class="stars" onsubmit={(e) => { e.preventDefault(); if (ownStars) void give(ownStars); }}>
          {#each [50, 100, 500] as n (n)}
            <button type="button" class={['st', { on: giving === n }]} disabled={giving !== null} onclick={() => give(n)}><Star size={15} fill="currentColor" strokeWidth={0} aria-hidden="true" />{n}</button>
          {/each}
          <input class="st own" bind:value={() => own, (v) => { if (/^\d{0,5}$/.test(v)) own = v; }} inputmode="numeric" enterkeyhint="send" autocomplete="off" placeholder={t('don.own')} aria-label={t('don.own')} />
          {#if ownStars}
            <button class={['send', { on: giving === ownStars }]} disabled={giving !== null}>{t('don.give')}<Star size={15} fill="currentColor" strokeWidth={0} aria-hidden="true" />{ownStars}</button>
          {/if}
        </form>
      {/if}
      <SupportMedal />
      <p class="fs-sub faint dfoot">{t('don.safe')}</p>
    </div>

<style>
  /* the donate page: one centred column that fits 375x812 without a scroll */
  .don { display: flex; flex-direction: column; align-items: center; padding: 0 var(--s-2); text-align: center; }
  .don-h { margin: var(--s-3) 0 var(--s-2); font: 800 var(--fs-t1)/1.1 var(--font-display); letter-spacing: -0.03em; text-wrap: balance; }
  .don > p { max-width: 320px; text-wrap: balance; }
  .pill { margin-top: var(--s-3); padding: 4px 12px; border-radius: var(--r-full); background: var(--surface-2); font: 600 var(--fs-cap)/1.4 var(--font-text); color: var(--text-2); }
  .num-card { align-self: stretch; display: flex; flex-direction: column; align-items: center; margin-top: var(--s-5); padding: var(--s-4) var(--s-4) 0;
    border-radius: var(--r-l); background: var(--surface); }
  .num { margin-top: 2px; font: 700 var(--fs-sec)/1.2 var(--font-display); letter-spacing: -0.01em; font-variant-numeric: tabular-nums; white-space: nowrap; }
  /* the copy: a plain tinted line across the card's foot, as iOS does it; it says "copied" for a moment */
  .cp { align-self: stretch; display: flex; align-items: center; justify-content: center; gap: 6px; margin-top: var(--s-3); min-height: 48px;
    border-top: 0.5px solid var(--separator); font: 600 var(--fs-body)/1 var(--font-text); color: var(--accent-text); transition: color var(--t-fast) var(--ease); }
  .cp.on { color: var(--success-text); }
  .cp:active { opacity: 0.6; }
  .banks-h { margin: var(--s-5) 0 var(--s-3); }
  .banks { align-self: stretch; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s-4) var(--s-2); }
  .bank { display: flex; flex-direction: column; align-items: center; gap: 6px; min-width: 0; }
  .bank:active { transform: scale(0.95); }
  .bank img { width: 46px; height: 46px; border-radius: var(--r-s); box-shadow: var(--shadow-thumb); }
  /* "Home Credit" whole at 320 too */
  .bank small { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font: 500 clamp(var(--fs-tab), 3.3vw, var(--fs-cap))/1.2 var(--font-text); letter-spacing: -0.01em; color: var(--text-2); }
  .stars { align-self: stretch; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--s-2); }
  .st { display: flex; align-items: center; justify-content: center; gap: 4px; min-width: 0; min-height: var(--ctl-l); border-radius: var(--r-m); background: var(--surface);
    font: 600 var(--fs-body)/1 var(--font-text); font-variant-numeric: tabular-nums; color: var(--text); transition: transform var(--t-fast) var(--ease), opacity var(--t-fast) var(--ease); }
  .st :global(svg), .send :global(svg) { flex: none; color: var(--gold); }
  .st:active:not(:disabled), .send:active:not(:disabled) { transform: scale(0.96); }
  .st.on, .send.on { opacity: 0.55; }
  /* --fs-row, 17 px: iOS doesn't zoom in on the field */
  .own { width: 100%; padding: 0 var(--s-1); text-align: center; font-size: var(--fs-row); }
  .own::placeholder { color: var(--text-2); }
  .own:focus { box-shadow: var(--field-focus); }
  .send { grid-column: 1 / -1; display: flex; align-items: center; justify-content: center; gap: 6px; min-height: var(--ctl-l); border-radius: var(--r-m);
    background: var(--surface); font: 600 var(--fs-body)/1 var(--font-text); font-variant-numeric: tabular-nums; color: var(--accent-text); }
  .dfoot { margin-top: var(--s-5); max-width: 280px; text-wrap: balance; }
</style>
