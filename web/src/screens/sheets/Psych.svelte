<script lang="ts">
  // KBTU's psychologist (session.me.psych; server bookings.py): the service's own free hours and what its form asks,
  // filled from my profile; Book sends it to the service. Booked: the hour. Their site down or changed: its link.
  // Nothing here is counted, kept on the phone or named in an error.
  import HeartHandshake from '@lucide/svelte/icons/heart-handshake';
  import CalendarCheck from '@lucide/svelte/icons/calendar-check';
  import { api, ApiErr, type Ts } from '../../lib/api';
  import type { Slots } from '../../lib/api/types';
  import { PSYCHOLOGIST } from '../../lib/academic';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { fmtPhone, kzPhone } from '../../lib/phone';
  import { dayMonth, dayNo, time, weekdayShort, whenLine } from '../../lib/time';
  import { haptic, openLink } from '../../lib/tg';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Chip from '../../ui/Chip.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import Field from '../../ui/Field.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Skeleton from '../../ui/Skeleton.svelte';

  let { overlay }: { overlay: Overlay } = $props();

  const CONSENT = 'psy1'; // server bookings.CONSENT: the line above the button
  let s = $state<Slots | null>(null);
  let day = $state<number | null>(null), at = $state<Ts | null>(null);
  let name = $state(''), phone = $state(''), email = $state(''), code = $state('');
  let answers = $state<Record<string, string>>({});
  let askCode = $state(false), badCode = $state(false), tried = $state(false), busy = $state(false);

  const link = () => openLink(PSYCHOLOGIST);
  const days = $derived([...new Map((s?.slots ?? []).map((x) => [dayNo(x), x])).entries()]);
  const cur = $derived(days.find(([n]) => n === day) ?? days[0]);
  const hours = $derived((s?.slots ?? []).filter((x) => cur && dayNo(x) === cur[0]));
  const word = (o: string) => (o === 'Online' ? t('psy.online') : o === 'Offline' ? t('psy.offline') : o); // their form is in English
  const okEmail = $derived(email.trim() ? /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) : !s?.needEmail && !askCode);
  const ready = $derived(at != null && !!name.trim() && !!kzPhone(phone) && okEmail && (s?.questions ?? []).every((q) => answers[q.id]?.trim()) && (!askCode || !!code.trim()));

  function load() {
    s = null;
    api.slots().then((x) => {
      s = x;
      name ||= x.name ?? ''; phone ||= fmtPhone(x.phone ?? ''); email ||= x.email ?? '';
    }, () => (s = { booked: null, slots: null }));
  }
  $effect(load);

  async function send() {
    tried = true;
    if (!ready) { haptic.error(); return; }
    busy = true;
    try {
      s = await api.bookSlot({ at, name: name.trim(), phone: kzPhone(phone), email: email.trim(), answers: { ...answers }, code: code.trim(), consent: CONSENT });
      haptic.ok();
    } catch (e) {
      haptic.error();
      const { code: kind, message: why } = e instanceof ApiErr ? e : { code: '', message: '' };
      if (why === 'code' || why === 'code_bad') { askCode = true; badCode = why === 'code_bad'; tried = false; }
      else if (why === 'taken') { say(t('psy.taken'), 'warning_3d'); if (s?.slots) s.slots = s.slots.filter((x) => x !== at); at = null; }
      else if (why === 'booked') load();
      else if (why === 'unsure' || why === 'network') { say(t('psy.unsure'), 'warning_3d'); close(overlay.id); }
      else if (kind === 'unavailable') s = { booked: null, slots: null };
      else say(t('common.error'), 'warning_3d');
    } finally { busy = false; }
  }

  async function forget() {
    try { await api.forgetSlot(); close(overlay.id); }
    catch { say(t('common.error'), 'warning_3d'); }
  }
</script>

<Sheet {overlay} icon={HeartHandshake} title={t('psy.title')} tall>
  {#if !s}
    <div class="body"><p class="t-callout dim" role="status">{t('psy.load')}</p><Skeleton kind="rows" n={4} /></div>
  {:else if s.booked}
    <EmptyState icon={CalendarCheck} tone="success" title={whenLine(s.booked)} text={`${t('psy.done')}. ${t('psy.doneText')}`} action={{ label: t('psy.forget'), onclick: forget }} />
  {:else if !s.slots?.length}
    <EmptyState icon={HeartHandshake} title={t(s.slots ? 'psy.none' : 'psy.fail')} action={{ label: t('psy.site'), onclick: link }} />
  {:else}
    <div class="body">
      <div class="days hscroll">
        {#each days as [n, x] (n)}<Chip selected={cur?.[0] === n} onclick={() => { day = n; at = null; haptic.select(); }}>{weekdayShort(x)}, {dayMonth(x)}</Chip>{/each}
      </div>
      <div class="grid">
        {#each hours as x (x)}<Chip full selected={at === x} onclick={() => { at = x; haptic.select(); }}>{time(x)}</Chip>{/each}
      </div>
      {#each s.questions ?? [] as q (q.id)}
        {#if q.options.length}
          <div class="q" role="group" aria-label={q.text}>
            <p class="lb">{q.options.includes('Online') ? t('psy.format') : q.text}</p>
            <div class="grid two">{#each q.options as o (o)}<Chip full selected={answers[q.id] === o} onclick={() => { answers[q.id] = o; haptic.select(); }}>{word(o)}</Chip>{/each}</div>
          </div>
        {:else}<Field label={q.text} bind:value={() => answers[q.id] ?? '', (v) => (answers[q.id] = v)} maxlength={500} error={tried && !answers[q.id]?.trim() ? t('ed.need') : undefined} />{/if}
      {/each}
      <Field label={t('psy.name')} bind:value={name} maxlength={100} autocomplete="name" error={tried && !name.trim() ? t('ed.need') : undefined} />
      <Field label={t('psy.phone')} bind:value={phone} type="tel" inputmode="tel" autocomplete="tel" maxlength={30} error={tried && !kzPhone(phone) ? t('ed.need') : undefined} />
      <Field label={t('psy.email')} bind:value={email} type="email" inputmode="email" autocomplete="email" maxlength={100} error={tried && !okEmail ? t('ed.need') : undefined} />
      {#if askCode}<Field label={t('psy.code')} bind:value={code} inputmode="numeric" autocomplete="one-time-code" maxlength={10} error={badCode ? t('psy.codeBad') : tried && !code.trim() ? t('ed.need') : undefined} />{/if}
      <Notice text={t('psy.consent')} />
    </div>
  {/if}
  {#snippet footer()}
    {#if s?.slots?.length && !s.booked}<Button kind="primary" size="l" full loading={busy} disabled={at == null} onclick={send}>{t('psy.go')}</Button>{/if}
  {/snippet}
</Sheet>

<style>
  .body { display: flex; flex-direction: column; gap: var(--gap-group); }
  .dim { color: var(--text-2); }
  .days { gap: var(--s-2); padding-block: var(--s-1); }
  .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--s-2); }
  .two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .q { display: flex; flex-direction: column; gap: var(--s-2); }
  .lb { padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
</style>
