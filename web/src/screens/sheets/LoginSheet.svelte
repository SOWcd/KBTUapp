<script lang="ts">
  // KBTU sign-in: Microsoft only. One big button; pressing it accepts the terms, said under
  // it with both links (no checkbox); it opens outside
  // Telegram, comes back by /ms.html, and the app reloads me when it's in sight again; someone new then types only the
  // student ID and year (Microsoft doesn't know them: KBTU leaves employeeId empty). Typed in before Oct 20 (relink)
  // or through the old portal: the same button confirms the row they have.
  // The iPhone app does all of it with no Telegram: Microsoft in the system's sign-in sheet, back with a claim only this
  // phone's session can take. An account that is in Telegram already is joined: this Apple sign-in opens it from then on.
  // The heading is what the person just tapped (`again`, lib/state/intent.ts), under it the two steps and which are left;
  // "confirmed" is said only once the student is in, never between the steps.
  import Check from '@lucide/svelte/icons/check';
  import Sheet from '../../ui/Sheet.svelte';
  import LogIn from '@lucide/svelte/icons/log-in';
  import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
  import Button from '../../ui/Button.svelte';
  import Field from '../../ui/Field.svelte';
  import Notice from '../../ui/Notice.svelte';
  import { api, ApiErr } from '../../lib/api';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { session, loadMe, wanted, forgetRecovery } from '../../lib/state/session.svelte';
  import { loadAfisha, phrase } from '../../lib/state/data.svelte';
  import { t, i18n } from '../../lib/i18n/index.svelte';
  import { haptic, inTelegram, openLink, openTelegramLink, on, telegramAppLink } from '../../lib/tg';
  import { microsoftClaim, native } from '../../lib/native';
  import { nowTs, parts } from '../../lib/time';
  import { count } from '../../lib/stats';
  import { SID, sidFlaw } from '../../lib/sid';
  import { asLink, verifyLink, whyOf } from '../../lib/state/intent';

  let { overlay, after, again = null, lock = false }: { overlay: Overlay; after?: () => void; again?: string | null; lock?: boolean } = $props();

  const legal = (doc: 'privacy' | 'terms') => { haptic.tap(); openLink(`${location.origin}/${doc}?lang=${i18n.lang}`); };
  const st = session.me?.student, relink = !!session.me?.relink;
  let busy = $state(false);
  let error = $state('');

  // Microsoft: away in the browser; back in sight, ask who I am now (confirmed, or the account's names to fill in)
  let away = $state(false);
  const pending = $derived(session.me?.msPending ?? null), moveOffer = $derived(session.me?.msMove ?? null), done = $derived(!!session.me?.student?.ms);
  // the creator's staff (server account.staff_ok): no student ID to type, only the names Microsoft lacks and the policy
  const only = $derived(!!session.me?.msOnly);
  const phone = native.has('mslink');
  // the road's counts (server stats.ROAD_APP), once a sheet: shown to a guest, the ID asked, a wrong ID typed
  const told = new Set<string>();
  const tell = (k: 'verify.show' | 'verify.id_show' | 'verify.id_invalid') => { if (!told.has(k)) { told.add(k); count(k); } };
  $effect(() => { if (st || moveOffer || done) return; if (!pending || !inTelegram && !phone) tell('verify.show'); else if (!only) tell('verify.id_show'); });
  async function inSheet() {
    busy = true;
    try {
      const claim = await microsoftClaim((await api.msStart()).url);
      if (!claim) return; // closed: nothing to say
      away = true; // confirmed at once (a student already): the sheet closes by itself, as after Telegram's way back
      await api.msClaim(claim);
      await loadMe();
    } catch (e) {
      haptic.error(); away = false;
      const why = e instanceof ApiErr ? e.message : '';
      error = t(why === 'linked' ? 'login.phoneLinked' : why === 'other_ms' ? 'login.phoneOther' : why === 'web_login' ? 'login.phoneWait' : 'common.error');
    } finally { busy = false; }
  }
  async function microsoft() {
    haptic.tap(); error = '';
    if (phone) { if (!busy) void inSheet(); return; }
    try { const { url } = await api.msStart(); away = true; openLink(url); }
    catch { haptic.error(); error = t('common.error'); }
  }
  $effect(() => {
    if (!away) return;
    // first the sign-in the browser released for me, if its start link opened nothing (/ms.html's "Doesn't open?"): 403 when none
    const back = () => {
      if (document.hidden) return;
      if (inTelegram) void api.msClaim('').catch(() => {}).then(() => loadMe());
      else void loadMe();
    };
    document.addEventListener('visibilitychange', back);
    const off = on('activated', back);
    return () => { document.removeEventListener("visibilitychange", back); off(); };
  });
  // back from Microsoft as someone new: the account's names (they win on the server too), only the ID and year to type
  $effect(() => { if (moveOffer) away = false; });
  $effect(() => { if (pending) { away = false; m.firstName = pending.first || m.firstName; m.lastName = pending.last || m.lastName; m.studentId ||= pending.prefill?.studentId ?? ''; } });
  // confirmed by Microsoft while this sheet waits (back from the browser, or the return launch's own sheet): it closes and
  // what I wanted runs; never left open asking a confirmed student for Microsoft again. over: once (submit's own way too)
  let over = false;
  $effect(() => {
    if (!done || over) return;
    over = true;
    if (away) { away = false; haptic.ok(); say(t('login.msDone'), 'sparkles_3d'); void loadAfisha(); }
    close(overlay.id); setTimeout(() => after?.(), 380);
  });

  // a lost Telegram: the KBTU account Microsoft just confirmed sits on another one; moved here (moveHere)
  // the iPhone app: this phone becomes that account's, so the app starts anew as it
  async function joinHere() {
    haptic.tap(); busy = true; error = '';
    const to = wanted(); // kept for this account, and the app comes back as another one: it goes along as a link
    try { await api.msJoin(moveOffer?.token ?? ''); if (to) location.replace('/?startapp=' + encodeURIComponent(asLink(to))); else location.reload(); }
    catch (e) {
      haptic.error(); busy = false;
      const conflict = e instanceof ApiErr && e.code === 'conflict';
      error = t(conflict && e.message === 'apple_linked' ? 'login.joinApple' : conflict && e.message === 'join_bot' ? 'login.joinBot' : conflict ? 'login.joinNo' : 'common.error');
      void loadMe();
    }
  }
  // this Telegram is another account's from now on: the app starts anew as it, or loadMe takes the new id for a lost session
  async function moveHere() {
    haptic.tap(); busy = true; error = '';
    try { await api.msMove(moveOffer?.token ?? ''); forgetRecovery(); location.reload(); return; }
    catch (e) {
      haptic.error();
      const why = e instanceof ApiErr ? e.message : '';
      error = why === 'move_wait' ? t('login.moveWait') : why === 'move_refused' ? t('login.moveNo') : t('common.error');
      void loadMe(); // the offer is used up or stale: the sheet shows the Microsoft button again
    } finally { busy = false; }
  }
  async function notNow() {
    haptic.tap(); busy = true; error = '';
    try { await api.msMoveCancel(); } catch { /* the offer lapses by itself in 15 minutes */ }
    await loadMe(); busy = false; close(overlay.id);
  }

  // engine: ui/Field could take autocapitalize and spellcheck (names in Words, the student ID in capitals)
  const caps = (how: string) => (n: HTMLElement) => { const i = n.querySelector('input'); if (i) { i.autocapitalize = how; if (how === 'characters') i.spellcheck = false; } };

  let m = $state({ lastName: '', firstName: '', studentId: '', course: 0 });
  // the example ID starts with this intake's year, so a first-year sees their own: the year of the last
  // August, as a 26B student still enters in spring 2027
  const yr = parts(nowTs()), sidEx = `${String(yr.m >= 7 ? yr.y : yr.y - 1).slice(2)}B123456`;
  const NAME = /^[\p{L}][\p{L}\-' ]{0,39}$/u;
  // the latest intake: this academic year's, and from September the next one's (server core.course_of)
  const lastYear = (yr.m >= 8 ? yr.y + 1 : yr.y) % 100;
  let left = $state(false); // out of the ID field: a short number is said only then
  const flaw = $derived(sidFlaw(m.studentId, lastYear, left));
  const FLAW = { cyr: 'login.sidCyr', shape: 'login.sidShape', year: 'login.sidYear', long: 'login.sidLong', short: 'login.sidShort' } as const;
  $effect(() => { if (flaw) tell('verify.id_invalid'); });
  // Microsoft's names are taken as they are (the server uses them); typed only where the account has none
  const mReady = $derived((!!pending?.last || NAME.test(m.lastName.trim())) && (!!pending?.first || NAME.test(m.firstName.trim()))
    && (only || !flaw && SID.test(m.studentId.trim().toUpperCase())) && !busy);  // the year comes from the ID (audit M3)
  async function submit(ev?: Event) {
    ev?.preventDefault();
    if (!pending || !mReady) return;
    busy = true; error = '';
    try {
      const me = await api.manualLogin({ lastName: m.lastName.trim(), firstName: m.firstName.trim(), studentId: m.studentId.trim().toUpperCase(), course: m.course }, session.policy);
      over = true; // the effect above leaves this way to me
      session.me = me; void loadMe(true); // that answer is me alone: the rest (which sign-ins I have, what a student sees) comes after it
      haptic.ok();
      try { localStorage.setItem('kb-arrive', String(session.me.id)); } catch { /* blocked: no drop, nothing lost */ } // Profile's first open: the badge drops in (Hero)
      say(phrase('say.welcome', { name: session.me.student?.firstName ?? '' }), 'partying_face_3d');
      await loadAfisha();
      close(overlay.id);
      setTimeout(() => after?.(), 380); // nothing else opens: the timetable's ask is Today's card (onboarding plan)
    } catch (e) {
      haptic.error();
      const why = e instanceof ApiErr ? e.message || e.code : '';
      error = e instanceof ApiErr && e.message === 'consent' ? t('login.reopen') : why === 'bad_input' ? t('login.badManual', { sid: sidEx }) : why === 'sid_taken' ? t('login.sidTaken') : why === 'sid_telegram' ? t('login.sidTelegram') : why === 'ms_first' ? t('login.msFirst') : t('common.error');
      if (why === 'ms_first' || why === 'sid_telegram') void loadMe(); // the Microsoft sign-in ran out, or is to be done anew after Telegram: the button again
      if (why === 'bad_input' && only) void loadMe(); // the creator took the staff word back meanwhile: the ID field comes back
    } finally { busy = false; }
  }
</script>

{#snippet consent()}
  <p class="what t-foot">{t('login.consent')}<br /><button type="button" onclick={() => legal('terms')}>{t('login.terms')}</button> · <button type="button" onclick={() => legal('privacy')}>{t('login.consentLink')}</button></p>
{/snippet}

<!-- what was tapped, how much is left, the two steps; at: the one to do now -->
{#snippet road(title: string, at: 0 | 1)}
  <header class="head" class:hero={lock}><b>{title}</b><span class="t-foot">{t(at ? 'login.steps1' : 'login.steps2')}</span></header>
  <ol class="steps">
    {#each [t('login.stepMs'), t(only ? 'login.stepRules' : 'login.stepSid')] as step, i (i)}
      <li class:now={i === at} class:done={i < at} aria-current={i === at ? 'step' : undefined}>
        <i>{#if i < at}<Check size={14} strokeWidth={3} aria-hidden="true" />{:else}{i + 1}{/if}</i>
        <span>{step}{#if i < at && pending}<small>{pending.email}</small>{/if}</span></li>
    {/each}
  </ol>
{/snippet}

{#snippet msButton(label: string)}
  <!-- Microsoft's own sign-in button look (their branding: the four squares, "Sign in with Microsoft") -->
  <button type="button" class="ms" onclick={microsoft}>
    <svg viewBox="0 0 21 21" width="21" height="21" aria-hidden="true"><path fill="#f25022" d="M0 0h10v10H0z"/><path fill="#7fba00" d="M11 0h10v10H11z"/><path fill="#00a4ef" d="M0 11h10v10H0z"/><path fill="#ffb900" d="M11 11h10v10H11z"/></svg>
    <span>{label}</span></button>
  {#if away && !phone}<p class="t-foot dim center">{t('login.msAway')}</p>{/if}
{/snippet}

<Sheet {overlay} icon={LogIn} title={t('cap.login')} full={lock} hold={lock ? () => !session.me?.student : undefined}>
  <form class="wrap" onsubmit={submit}>
    {#if !inTelegram && !phone}
      <header class="head"><b>{t(whyOf(again))}</b></header>
      <p class="t-body dim center">{t('web.verify')}</p>
      <Button kind="primary" size="l" full onclick={() => { away = true; openTelegramLink(telegramAppLink(verifyLink(wanted()))); }}>{t('tgo.open')}</Button>
    {:else if st}
      <!-- confirmed through the old portal: only the Microsoft button, nothing to type -->
      {@render msButton(t('login.msConfirm'))}
      {@render consent()}
    {:else if moveOffer && !moveOffer.join}
      <!-- a lost Telegram: whose account it is, what the old Telegram loses, one red button (owner, Dec 21: serious) -->
      <div class="rebind">
        <span class="alert" aria-hidden="true"><TriangleAlert size={28} /></span>
        <b class="title">{t(moveOffer.apple ? 'login.joinTitle' : 'login.rebindTitle')}</b>
        <div class="who"><b>{moveOffer.name}</b>{#if moveOffer.mail}<i>{moveOffer.mail}</i>{/if}</div>
        <p class="t-body dim">{t(moveOffer.apple ? 'login.rebindApple' : 'login.rebindText')}</p>
        {#if !moveOffer.apple}<p class="t-foot dim">{t('login.rebindPass')}</p>{/if}
      </div>
      {#if !moveOffer.apple}<Button kind="primary" destructive size="l" full onclick={moveHere} loading={busy}>{t('login.rebindBtn')}</Button>{/if}
      <Button kind="plain" size="l" full onclick={notNow} disabled={busy}>{t('login.rebindCancel')}</Button>
    {:else if moveOffer?.join}
      <!-- the iPhone app: the account this person already has, opened here; nothing is lost anywhere -->
      <div class="rebind">
        <b class="title">{t('login.joinTitle')}</b>
        <div class="who"><b>{moveOffer.name}</b>{#if moveOffer.mail}<i>{moveOffer.mail}</i>{/if}</div>
        <p class="t-body dim">{t('login.joinText')}</p>
      </div>
      <Button kind="primary" size="l" full onclick={joinHere} loading={busy}>{t('login.joinBtn')}</Button>
      <Button kind="plain" size="l" full onclick={notNow} disabled={busy}>{t('login.rebindCancel')}</Button>
    {:else if pending}
      {@render road(t(whyOf(again)), 1)}
      {#if !pending.last || !pending.first}
        <div {@attach caps('words')}><Field label={t('login.lastName')} bind:value={m.lastName} autocomplete="family-name" enterkeyhint="next" maxlength={40} /></div>
        <div {@attach caps('words')}><Field label={t('login.firstName')} bind:value={m.firstName} autocomplete="given-name" enterkeyhint="next" maxlength={40} /></div>
      {/if}
      {#if !only}
        <!-- the red line under the field comes while typing: heard too -->
        <div class="sid" role="group" aria-live="polite" onfocusin={() => (left = false)} onfocusout={() => (left = true)} {@attach caps('characters')}><Field label={t('login.sid')} bind:value={m.studentId}
          error={flaw ? t(FLAW[flaw], { sid: sidEx, year: lastYear }) : undefined} placeholder={t('login.sidEg', { sid: sidEx })} autocomplete="off" enterkeyhint="done" maxlength={12} /></div>
        <p class="t-foot dim">{t('login.manualNote')}</p>
      {/if}
      {#if error}<Notice tone="danger" text={error} />{/if}
      <Button kind="primary" size="l" full type="submit" disabled={!mReady} loading={busy}>{t('login.submit')}</Button>
      {@render consent()}
    {:else}
      {#if relink}<Notice text={t('login.relink')} />{/if}
      {@render road(t(whyOf(again)), 0)}
      {@render msButton(t('login.ms'))}
      <p class="t-foot dim center pass">{t('login.noPass')}</p>
      {@render consent()}
      <p class="t-foot dim center">{t(phone ? 'login.joinHint' : 'login.moveHint')}</p>
    {/if}
    {#if error && !pending}<Notice tone="danger" text={error} />{/if}
  </form>
</Sheet>

<style>
  .sid :global(input) { text-transform: uppercase; } /* a typed "b" shows as "B"; it's sent upper-cased */
  .wrap { display: flex; flex-direction: column; gap: var(--s-3); padding-top: var(--s-2); }
  /* Microsoft's own sign-in button (their brand: white, the four squares, near-black ink): not the app's Button */
  .ms { position: relative; overflow: hidden; width: 100%; display: flex; align-items: center; justify-content: center; gap: var(--s-3); height: 56px; border-radius: var(--r-l);
    background: #fff; color: #1b1b1b; font: 600 var(--fs-row)/1 var(--font-text); box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.12), var(--shadow-card);
    transition: transform var(--t-fast) var(--ease); }
  /* a glint crosses the button now and then: the one thing to tap */
  .ms::after { content: ''; position: absolute; inset: 0; background: linear-gradient(105deg, transparent 35%, rgba(255, 255, 255, 0.85) 50%, transparent 65%);
    transform: translateX(-120%); animation: glint 3.6s ease-in-out 1.2s infinite; pointer-events: none; mix-blend-mode: overlay; }
  @keyframes glint { 0%, 70% { transform: translateX(-120%); } 100% { transform: translateX(120%); } }
  .ms:active { transform: scale(0.98); }
  :global(html.lowfx) .ms::after { display: none; }
  .head { display: flex; flex-direction: column; align-items: center; gap: var(--s-2); padding: var(--s-2) var(--s-3) var(--s-1); text-align: center; }
  .head b { font: 700 var(--fs-t1)/1.15 var(--font-display, var(--font-text)); letter-spacing: -0.015em; text-wrap: balance; }
  .head.hero { padding: 8vh var(--s-3) 3vh; }
  /* the entrance's own timeline: a numeral in a small disc, a hairline between them; the step to do is ink */
  .steps { margin: var(--s-1) 0 var(--s-2); padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); list-style: none; color: var(--text-2); }
  .steps li { position: relative; display: flex; align-items: flex-start; gap: var(--s-3); font: 450 var(--fs-body)/1.35 var(--font-text); }
  .steps li:first-child { padding-bottom: var(--s-4); }
  .steps li:first-child::before { content: ''; position: absolute; left: 12.5px; top: 30px; bottom: 4px; width: 1px; background: var(--line-2); }
  .steps i { display: grid; place-items: center; flex: none; width: 26px; height: 26px; border-radius: var(--r-full); background: var(--fill); color: var(--text-2);
    font: 600 var(--fs-sub)/1 var(--font-text); font-variant-numeric: tabular-nums; }
  .steps span { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding-top: 3px; }
  .steps small { font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--text-2); overflow-wrap: anywhere; }
  .steps .now { color: var(--text); font-weight: 600; }
  .steps .now i { background: var(--text); color: var(--bg); }
  .center { text-align: center; margin-top: calc(-1 * var(--s-1)); }
  .rebind { display: flex; flex-direction: column; align-items: center; gap: var(--s-3); text-align: center; padding: var(--s-2) 0; }
  .alert { display: grid; place-items: center; width: 64px; height: 64px; border-radius: 50%; color: var(--danger-text); background: var(--danger-soft); }
  .rebind .title { font: 700 var(--fs-t3)/1.2 var(--font-display, var(--font-text)); letter-spacing: -0.01em; text-wrap: balance; }
  .who { display: flex; flex-direction: column; gap: 2px; width: 100%; padding: var(--s-3) var(--s-4); border-radius: var(--r-group); background: var(--surface); box-shadow: var(--elev-1); }
  .who b { font: 600 var(--fs-row)/1.3 var(--font-text); }
  .who i { font: 450 var(--fs-body)/1.35 var(--font-text); font-style: normal; color: var(--text-2); }
  .what { margin: 2px 0 0; text-align: center; color: var(--text-3); line-height: 1.45; }
  .what button { color: var(--accent-text); font-weight: 600; }
</style>
