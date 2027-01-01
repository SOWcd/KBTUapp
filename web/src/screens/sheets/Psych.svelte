<script lang="ts">
  // KBTU's psychologist (session.me.psych; server bookings.py): the service's own free hours and what its form asks,
  // filled from my profile; Book sends it to the service. Booked: the hour. Their site down or changed: its link.
  // Nothing here is counted, kept on the phone or named in an error.
  // Two looks: a (everyone's) a strip of days over that day's hours, the profile's details folded into one row until
  // "Edit"; b (?psy=b) every day with its hours down the page, the form open. No words about the person or why they
  // came: only where, when and where the details go.
  // shortcut: a link switch for the owner to compare; once he picks, the other look's branches go
  import { onDestroy } from 'svelte';
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import CalendarCheck from '@lucide/svelte/icons/calendar-check';
  import { api, ApiErr, type Ts } from '../../lib/api';
  import type { Slots } from '../../lib/api/types';
  import { PSYCHOLOGIST } from '../../lib/academic';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { quiet } from '../../lib/stats';
  import { fmtPhone, kzPhone } from '../../lib/phone';
  import { dayMonth, dayNo, monthName, parts, time, weekday, weekdayShort, whenLine } from '../../lib/time';
  import { haptic, openLink } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Chip from '../../ui/Chip.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Segmented from '../../ui/Segmented.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  let { overlay }: { overlay: Overlay } = $props();
  quiet.on = true;
  onDestroy(() => (quiet.on = false));
  // an answer may come after the sheet closed: said still, never counted
  const sorry = () => { const was = quiet.on; quiet.on = true; say(t('common.error'), 'warning_3d'); quiet.on = was; };

  const agenda = new URLSearchParams(location.search).get('psy') === 'b';
  const CONSENT = 'psy1'; // server bookings.CONSENT: the line above the button
  let s = $state<Slots | null>(null);
  let day = $state<number | null>(null), at = $state<Ts | null>(null);
  let name = $state(''), phone = $state(''), email = $state(''), code = $state('');
  let answers = $state<Record<string, string>>({});
  let askCode = $state(false), badCode = $state(false), tried = $state(false), unsure = $state(false), busy = $state(false);
  let edit = $state(agenda); // the details as fields; look a: only when the profile's are incomplete, or by "Edit"

  const link = () => openLink(PSYCHOLOGIST);
  const days = $derived([...new Map((s?.slots ?? []).map((x) => [dayNo(x), x])).entries()]);
  const cur = $derived(days.find(([n]) => n === day) ?? days[0]);
  const hours = $derived((s?.slots ?? []).filter((x) => cur && dayNo(x) === cur[0]));
  const word = (o: string) => (o === 'Online' ? t('psy.online') : o === 'Offline' ? t('psy.offline') : o); // their form is in English
  const tel = $derived(kzPhone(phone) ?? phone.replace(/[\s()-]/g, '')); // or another country's, as written
  const okPhone = $derived(/^\+?\d{10,15}$/.test(tel));
  const okEmail = $derived(email.trim() ? /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) : !s?.needEmail && !askCode);
  const ready = $derived(at != null && !!name.trim() && okPhone && okEmail && (s?.questions ?? []).every((q) => answers[q.id]?.trim()) && (!askCode || !!code.trim()));

  function load() {
    s = null;
    api.slots().then((x) => {
      s = x;
      name ||= x.name ?? ''; phone ||= fmtPhone(x.phone ?? ''); email ||= x.email ?? '';
      edit ||= !(name.trim() && okPhone && email.trim() && okEmail);
    }, () => (s = { booked: null, slots: null }));
  }
  $effect(load);

  async function send() {
    tried = true;
    if (!ready) { edit = true; haptic.error(); return; }
    busy = true;
    try {
      s = await api.bookHour({ at, name: name.trim(), phone: tel, email: email.trim(), answers: { ...answers }, code: code.trim(), consent: CONSENT });
      haptic.ok();
    } catch (e) {
      haptic.error();
      const { code: kind, message: why } = e instanceof ApiErr ? e : { code: '', message: '' };
      if (why === 'code' || why === 'code_bad') { askCode = true; badCode = why === 'code_bad'; tried = false; }
      else if (why === 'taken') { say(t('psy.taken'), 'warning_3d'); if (s?.slots) s.slots = s.slots.filter((x) => x !== at); at = null; }
      else if (why === 'booked') load();
      else if (kind === 'unavailable') { unsure = why !== 'slots'; s = { booked: null, slots: null }; } // unsure: no word from them, it may be booked
      else sorry();
    } finally { busy = false; }
  }

  async function forget() {
    try { await api.forgetSlot(); close(overlay.id); }
    catch { sorry(); }
  }
</script>

{#snippet times(list: Ts[])}
  <div class="grid">
    {#each list as x (x)}<Chip full selected={at === x} onclick={() => { at = x; haptic.select(); }}>{time(x)}</Chip>{/each}
  </div>
{/snippet}

<Sheet {overlay} icon={HeartHandshake} title={t('psy.title')} heading={t('psy.head')} tall>
  {#if !s}
    <div class="body"><p class="sub" role="status">{t('psy.load')}</p><Skeleton kind="rows" n={4} /></div>
  {:else if s.booked}
    <!-- booked: that it went through, when and where, and how to change it; the one thing to do here is quiet -->
    <div class="body">
      <p class="sub">{t('psy.sub')}</p>
      <Group footnote={t('psy.doneText')}><Row icon={CalendarCheck} title={whenLine(s.booked)} subtitle={t('psy.done')} /></Group>
      <Group><Row tone="action" title={t('psy.forget')} onclick={forget} /></Group>
    </div>
  {:else if !s.slots?.length}
    <EmptyState icon={HeartHandshake} title={t(unsure ? 'psy.unsure' : s.slots ? 'psy.none' : 'psy.fail')} action={{ label: t('psy.site'), onclick: link }} />
  {:else}
    <div class="body">
      <p class="sub">{t('psy.sub')}</p>
      {#if agenda}
        {#each days as [n, x] (n)}
          <section class="blk pane">
            <p class="lbl day-name">{weekday(x)}, {dayMonth(x)}</p>
            {@render times((s.slots ?? []).filter((y) => dayNo(y) === n))}
          </section>
        {/each}
      {:else}
        <section class="blk">
          <p class="lbl"><span>{t('psy.day')}</span>{#if cur}<span>{monthName(cur[1])}</span>{/if}</p>
          <div class="days hscroll">
            {#each days as [n, x] (n)}
              <button class="day press" class:on={cur?.[0] === n} aria-pressed={cur?.[0] === n} aria-label="{weekday(x)}, {dayMonth(x)}"
                onclick={() => { day = n; at = null; haptic.select(); }}><small>{weekdayShort(x)}</small><b>{parts(x).d}</b></button>
            {/each}
          </div>
        </section>
        <section class="blk">
          <p class="lbl">{t('psy.time')}</p>
          {@render times(hours)}
        </section>
      {/if}
      {#each s.questions ?? [] as q (q.id)}
        {@const label = q.options.includes('Online') ? t('psy.format') : q.text}
        <div class="blk" role="group" aria-label={label}>
          <p class="lbl" class:bad={tried && !answers[q.id]}>{label}</p>
          {#if q.options.length === 2}
            <Segmented items={q.options.map((o) => ({ value: o, label: word(o) }))} bind:value={answers[q.id]} {label} onchange={() => haptic.select()} />
          {:else}
            <div class="grid two">{#each q.options as o (o)}<Chip full selected={answers[q.id] === o} onclick={() => { answers[q.id] = o; haptic.select(); }}>{word(o)}</Chip>{/each}</div>
          {/if}
        </div>
      {/each}
      <section class="blk">
        {#if !edit}<p class="lbl">{t('psy.you')}</p>{/if}
        {#if edit}
          <Field label={t('psy.name')} bind:value={name} maxlength={100} autocomplete="name" error={tried && !name.trim() ? t('ed.need') : undefined} />
          <Field label={t('psy.phone')} bind:value={phone} type="tel" inputmode="tel" autocomplete="tel" maxlength={30} error={tried && !okPhone ? t('ed.need') : undefined} />
          <Field label={t('psy.email')} bind:value={email} type="email" inputmode="email" autocomplete="email" maxlength={100} error={tried && !okEmail ? t('ed.need') : undefined} />
        {:else}
          <Group><Row title={name} subtitle="{phone} · {email}" value={t('psy.edit')} whole onclick={() => (edit = true)} /></Group>
        {/if}
        {#if askCode}<Field label={t('psy.code')} bind:value={code} inputmode="numeric" autocomplete="one-time-code" maxlength={10} error={badCode ? t('psy.codeBad') : tried && !code.trim() ? t('ed.need') : undefined} />{/if}
      </section>
      <Notice text={t('psy.consent')} />
    </div>
  {/if}
  {#snippet footer()}
    {#if s?.slots?.length && !s.booked}<Button kind="primary" size="l" full loading={busy} disabled={at == null} onclick={send}>{t('psy.go')}{at == null ? '' : ` · ${weekdayShort(at)}, ${time(at)}`}</Button>{/if}
  {/snippet}
</Sheet>

<style>
  .body { display: flex; flex-direction: column; gap: var(--gap-group); }
  .sub { font: var(--type-body); letter-spacing: var(--track-body); color: var(--text-2); }
  .blk { display: flex; flex-direction: column; gap: var(--s-2); }
  /* a block's name: Field's own label, so the form reads as one column */
  .lbl { display: flex; justify-content: space-between; gap: var(--s-3); padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .lbl.bad { color: var(--danger-text); }
  .days { gap: var(--s-2); padding-block: var(--s-1); }
  /* a day: the weekday over its number, the chosen one in ink, as a chosen hour is */
  .day { flex: none; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--s-1); width: var(--row-h2); height: calc(var(--row-h2) + var(--s-2));
    border-radius: var(--r-m); background: var(--fill); color: var(--text); scroll-snap-align: start; -webkit-tap-highlight-color: transparent; }
  .day small { font: var(--type-cap); color: var(--text-3); }
  .day b { font: var(--type-heading); letter-spacing: var(--track-heading); font-variant-numeric: tabular-nums; }
  .day.on { background: var(--text); color: var(--bg); }
  .day.on small { color: inherit; }
  /* as many hours in a row as fit whole: four at 375 px, three at 320 */
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(76px, 1fr)); gap: var(--s-2); }
  .two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pane { gap: var(--s-3); padding: var(--s-4); border-radius: var(--r-group); background: var(--surface); }
  .day-name { padding: 0; color: var(--text); font: var(--type-label); }
  .day-name::first-letter { text-transform: uppercase; }
</style>
