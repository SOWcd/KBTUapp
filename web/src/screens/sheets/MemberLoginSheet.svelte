<script lang="ts">
  // A client deployment's sign-in (no university account there; server logic/memberlist.py): the e-mail the organiser's
  // list has, then the 6-digit code sent to it. The name and the ID come from the list, so nothing else is typed. The
  // server answers the same for an address that isn't listed, and so does this sheet: it never says who is on the list.
  // Pressing the last button accepts the terms, said under it with both links (as the university sign-in does).
  import MailCheck from '@lucide/svelte/icons/mail-check';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Field from '../../ui/Field.svelte';
  import Notice from '../../ui/Notice.svelte';
  import { ApiErr } from '../../lib/api';
  import { call } from '../../lib/api/client'; // this sheet's two calls stay with it, out of the start bundle
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { session, loadMe } from '../../lib/state/session.svelte';
  import { loadAfisha, phrase } from '../../lib/state/data.svelte';
  import { t, i18n } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff'; // this sheet's own words sit with the staff's, out of the start bundle
  import { haptic, inTelegram, openLink, openTelegramLink, telegramAppLink } from '../../lib/tg';

  let { overlay, after, lock = false }: { overlay: Overlay; after?: () => void; again?: string | null; lock?: boolean } = $props();

  const legal = (doc: 'privacy' | 'terms') => { haptic.tap(); openLink(`${location.origin}/${doc}?lang=${i18n.lang}`); };
  const WAIT = 60; // the server's minute between two codes (memberlist.RESEND)
  let email = $state(''), code = $state(''), sentTo = $state(''), busy = $state(false), error = $state('');
  let left = $state(0); // seconds until "Send again" works
  $effect(() => {
    if (left <= 0) return;
    const id = setTimeout(() => (left -= 1), 1000);
    return () => clearTimeout(id);
  });
  const address = $derived(email.trim().toLowerCase());
  const digits = $derived(code.replace(/\D/g, '').slice(0, 6));

  const why = (e: unknown) => (e instanceof ApiErr ? e.message || e.code : '');
  async function send(ev?: Event) {
    ev?.preventDefault();
    if (busy || (sentTo && left > 0)) return;
    if (!/^\S+@\S+\.\S+$/.test(address)) { error = sw('member.badEmail'); return; }
    busy = true; error = '';
    try {
      await call('POST', '/members/code', { email: address });
      haptic.ok(); sentTo = address; code = ''; left = WAIT;
    } catch (e) {
      haptic.error();
      const w = why(e);
      if (w === 'verified') { await loadMe(); close(overlay.id); return; } // confirmed elsewhere meanwhile
      error = w === 'member_code' || w === 'rate_limited' ? sw('member.wait') : w === 'email' ? sw('member.badEmail') : t('common.error');
    } finally { busy = false; }
  }
  async function confirm(ev?: Event) {
    ev?.preventDefault();
    if (busy || digits.length !== 6) return;
    busy = true; error = '';
    try {
      await call('POST', '/members/confirm', { code: digits, consentVersion: session.policy });
      await loadMe();
      haptic.ok();
      try { localStorage.setItem('kb-arrive', String(session.me?.id)); } catch { /* blocked: no drop, nothing lost */ } // Profile's first open: the badge drops in (Hero)
      say(phrase('say.welcome', { name: session.me?.student?.firstName ?? '' }), 'partying_face_3d');
      void loadAfisha();
      close(overlay.id);
      setTimeout(() => after?.(), 380);
    } catch (e) {
      haptic.error();
      const w = why(e);
      error = w === 'consent' ? t('login.reopen') : w === 'code' ? sw('member.badCode') : w === 'sid_taken' ? t('login.sidTaken') : t('common.error');
      if (w === 'code') code = '';
    } finally { busy = false; }
  }
  // the sixth digit sends it (typed, or filled in by the keyboard from the mail)
  let tried = '';
  $effect(() => { if (digits.length === 6 && digits !== tried && !busy) { tried = digits; void confirm(); } });
  const other = () => { haptic.tap(); sentTo = ''; code = ''; error = ''; };
</script>

<Sheet {overlay} icon={MailCheck} title={sw('member.title')} full={lock} hold={lock ? () => !session.me?.student : undefined}>
  {#if !inTelegram}
    <div class="wrap">
      <p class="t-body">{t('web.verify')}</p>
      <Button kind="primary" size="l" full onclick={() => openTelegramLink(telegramAppLink('verify'))}>{t('tgo.open')}</Button>
    </div>
  {:else if !sentTo}
    <form class="wrap" onsubmit={send}>
      <div class="say">
        <b>{sw('member.big')}</b>
        <p>{sw('member.text')}</p>
      </div>
      <Field label={sw('member.email')} bind:value={email} type="email" inputmode="email" autocomplete="email" enterkeyhint="send" maxlength={254} placeholder="name@example.edu" />
      {#if error}<Notice tone="danger" text={error} />{/if}
      <Button kind="primary" size="l" full type="submit" disabled={!address} loading={busy}>{sw('member.send')}</Button>
    </form>
  {:else}
    <form class="wrap" onsubmit={confirm}>
      <div class="say">
        <b>{sw('member.code')}</b>
        <p>{sw('member.sent', { email: sentTo })}</p>
      </div>
      <div class="code"><Field label={sw('member.code')} bind:value={code} inputmode="numeric" autocomplete="one-time-code" enterkeyhint="done" maxlength={6} placeholder="······" /></div>
      {#if error}<Notice tone="danger" text={error} />{/if}
      <Button kind="primary" size="l" full type="submit" disabled={digits.length !== 6} loading={busy}>{sw('member.confirm')}</Button>
      <p class="what t-foot">{t('login.consent')}<br /><button type="button" onclick={() => legal('terms')}>{t('login.terms')}</button> · <button type="button" onclick={() => legal('privacy')}>{t('login.consentLink')}</button></p>
      <div class="more">
        <button type="button" disabled={left > 0 || busy} onclick={() => send()}>{left > 0 ? sw('member.againIn', { n: left }) : sw('member.again')}</button>
        <button type="button" onclick={other}>{sw('member.other')}</button>
      </div>
      <p class="t-foot hint">{sw('member.noList')}</p>
    </form>
  {/if}
</Sheet>

<style>
  .wrap { display: flex; flex-direction: column; gap: var(--s-3); padding-top: var(--s-2); }
  .say { display: flex; flex-direction: column; gap: var(--s-2); padding: var(--s-2) var(--s-2) var(--s-1); }
  .say b { font: 700 var(--fs-t1)/1.15 var(--font-display, var(--font-text)); letter-spacing: -0.015em; text-wrap: balance; }
  .say p { margin: 0; font: 450 var(--fs-body)/1.4 var(--font-text); color: var(--text-2); text-wrap: pretty; overflow-wrap: anywhere; }
  /* the code: six wide-set digits in the middle of their box, the label only for screen readers (the headline says it) */
  .code :global(.lb) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .code :global(input) { min-height: 64px; text-align: center; font: 700 var(--fs-t1)/1 var(--font-display, var(--font-text)); font-variant-numeric: tabular-nums;
    letter-spacing: 0.32em; text-indent: 0.32em; }
  .what { margin: 2px 0 0; text-align: center; color: var(--text-3); line-height: 1.45; }
  .what button { color: var(--accent-text); font-weight: 600; }
  .more { display: flex; justify-content: center; gap: var(--s-5); flex-wrap: wrap; }
  .more button { min-height: 44px; padding: 0 var(--s-2); font: 600 var(--fs-body)/1 var(--font-text); color: var(--accent-text); font-variant-numeric: tabular-nums; }
  .more button:disabled { color: var(--text-3); }
  .hint { margin: 0; text-align: center; color: var(--text-3); }
</style>
