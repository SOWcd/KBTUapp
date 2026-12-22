<script lang="ts">
  // The event editor's pages behind its main rows (EventEditor pushes one at a time): the description, the price, the
  // seats, the sign-up's end, who it is for, and the check before Publish/Save with its one-tap fixes.
  import Sparkles from '@lucide/svelte/icons/sparkles';
  import Globe from '@lucide/svelte/icons/globe';
  import Crown from '@lucide/svelte/icons/crown';
  import TagIcon from '@lucide/svelte/icons/tag';
  import CalendarCheck from '@lucide/svelte/icons/calendar-check';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import CircleCheck from '@lucide/svelte/icons/circle-check';
  import Segmented from '../../ui/Segmented.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import Notice from '../../ui/Notice.svelte';
  import Button from '../../ui/Button.svelte';
  import type { MenuItem } from '../../ui/menu';
  import type { Finding } from '../../lib/eventCheck';
  import { nameOf } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn } from '../../lib/i18n/index.svelte';
  import { sw } from '../../lib/i18n/staff';
  import { haptic } from '../../lib/tg';
  import { SERIOUS } from './editorForm';
  import { aiWrite, fix, submit } from './editorActions';
  import type { Editor } from './editorState.svelte';

  let { ed, page }: { ed: Editor; page: 'about' | 'price' | 'seats' | 'reg' | 'who' | 'check' } = $props();
  const f = $derived(ed.f);
  const err = $derived(ed.err);

  // the pull-downs (2-4 choices) on a row's value
  const LEAD = { president: 'ed.leadPres', vice: 'ed.leadVice', head: 'ed.leadHead' } as const;
  const whoMenu = $derived<MenuItem[]>([
    { label: sw('ed.whoAll'), checked: !f.teamOnly && !f.leaders, onselect: () => { f.teamOnly = false; f.leaders = false; } },
    { label: sw('ed.whoTeam'), checked: f.teamOnly, onselect: () => { f.teamOnly = true; f.leaders = false; } },
    ...(ed.oversee ? [{ label: sw('ed.whoLeaders'), checked: f.leaders, onselect: () => { f.leaders = true; f.teamOnly = false; } }] : []),
  ]);
  const leadMenu = $derived<MenuItem[]>((['president', 'vice', 'head'] as const).map((k) => ({ label: sw(LEAD[k]), checked: f.leadersFrom === k, onselect: () => { f.leadersFrom = k; } })));
  const tagMenu = $derived<MenuItem[]>([
    ...(ed.deptOnly && f.meeting ? [] : [{ label: sw('ed.meetingAll'), checked: f.meetingTag == null && !f.forBoard, onselect: () => { f.meetingTag = null; f.forBoard = false; } }]),
    // the board (Head+, from roles): built in, no tag to make
    ...(ed.deptOnly ? [] : [{ label: sw('ed.meetingBoard'), checked: f.forBoard, onselect: () => { f.meetingTag = null; f.forBoard = true; } }]),
    ...ed.tags.filter((g) => !ed.deptOnly || ed.ownDepts.includes(g.id)).map((g) => ({ label: g.name, checked: !f.forBoard && f.meetingTag === g.id, onselect: () => { f.meetingTag = g.id; f.forBoard = false; } })),
    ...(ed.tags.length ? [] : [{ label: sw('ed.meetingSetup'), onselect: () => sheets.teamSetup(ed.org, ed.readTags) }]),
  ]);

  // the check's notes: each its words and its one-tap fix (a price only for those who may set it)
  const fixable = (x: Finding) => ed.canPrice || !['priceText', 'priceDiff'].includes(x.id);
  const n = (x: number) => x.toLocaleString('ru-RU');
  const noteText = (x: Finding) => ('n' in x ? t(`ex.f.${x.id}`, { n: n(x.n) }) : t(`ex.f.${x.id}`));
  const fixLabel = (x: Finding) => x.id === 'priceText' ? t('ex.fix.paid', { n: n(x.n) }) : x.id === 'priceDiff' ? t('ex.fix.price', { n: n(x.n) })
    : x.id === 'seatsText' ? t('ex.fix.seats', { n: x.n }) : t(`ex.fix.${({ past: 'time', noPlace: 'place', noCover: 'cover', noAbout: 'about', longTitle: 'title', clubInTitle: 'clubTitle' } as const)[x.id]}`);
</script>

{#if page === 'about'}
  <Field label={sw('ed.about')} multiline rows={7} bind:value={ed.f.description} maxlength={2000} placeholder={sw('ed.aboutPh')} />
  {#if !ed.isMeeting && !f.teamOnly && !f.leaders}<p class="hint">{t('ce.aboutHint')}</p>{/if}<!-- only public events go to the AI -->
  {#if session.board}
    {#if ed.suggestion}
      <Notice tone="accent" title={t('ex.aiSuggest')}>
        <p class="sugt">{ed.suggestion}</p>
        <div class="btns sugb"><Button kind="gray" size="s" onclick={() => (ed.suggestion = '')}>{t('ex.aiKeep')}</Button>
          <Button kind="tinted" size="s" onclick={() => { ed.touch(); f.description = ed.suggestion; ed.suggestion = ''; haptic.ok(); }}>{t('ex.aiUse')}</Button></div>
      </Notice>
    {:else}
      <span class="lone"><Button kind="tinted" size="s" loading={ed.writing} onclick={() => aiWrite(ed)}>{#snippet icon()}<Sparkles size={16} />{/snippet}{t('ex.aiWrite')}</Button></span>
      {#if !f.description.trim()}<p class="hint">{t('ex.aiHint')}</p>{/if}
    {/if}
  {/if}

{:else if page === 'price'}
  <!-- Free or Paid as a choice in sight, never a switch further down -->
  <Segmented items={[{ value: 'free', label: t('ex.free') }, { value: 'paid', label: t('ex.paidSeg') }]} value={f.paid ? 'paid' : 'free'} label={t('ex.price')}
    onchange={(v) => { ed.touch(); f.paid = v === 'paid'; }} />
  {#if f.paid}
    <Field label={sw('ed.price')} bind:value={ed.f.price} type="number" inputmode="numeric" placeholder="2000" error={ed.tried && err.price ? err.price : undefined} />
    <Field label={sw('ed.payTo')} bind:value={ed.f.payTo} maxlength={80} placeholder={sw('ed.payToPh')} error={ed.tried && err.payTo ? err.payTo : undefined} />
    <Field label={sw('ed.payPhone')} bind:value={ed.f.payPhone} type="tel" inputmode="tel" autocomplete="tel" placeholder="+7 (707) 123 45 67" error={ed.tried && err.payPhone ? err.payPhone : undefined} />
    <p class="hint">{sw('ed.payHint')}</p>
    <Field label={sw('ed.freeFirst')} bind:value={ed.f.freeFirst} type="number" inputmode="numeric" placeholder={sw('ed.freeFirstPh')} error={ed.tried && err.freeFirst ? err.freeFirst : undefined} />
    <p class="hint">{sw('ed.freeFirstHint')}</p>
  {:else}<p class="hint">{sw('ed.paidHint')}</p>{/if}

{:else if page === 'seats'}
  <!-- limited or not: picked by hand, nothing chosen until then -->
  <Segmented items={[{ value: 'limited', label: sw('ed.capLimited') }, { value: 'unlimited', label: t('ex.unlimited') }]} value={f.cap} label={sw('ed.seats')}
    onchange={(v) => { ed.touch(); f.cap = v; }} />
  {#if f.cap === 'limited'}<Field label={sw('ed.seats')} bind:value={ed.f.seats} type="number" inputmode="numeric" placeholder="50" error={ed.tried && err.seats ? err.seats : undefined} />
  {:else if f.cap === 'unlimited'}<p class="hint">{sw('ed.capOpen')}</p>
  {:else if ed.tried && err.seats}<p class="err">{err.seats}</p>{/if}

{:else if page === 'reg'}
  <!-- until the start, a date before it, or (free and uncapped) the end: one choice in sight -->
  <Segmented items={[{ value: 'start', label: t('ex.untilStart') }, { value: 'date', label: t('ex.untilDate') }, ...(ed.lateOk ? [{ value: 'end', label: t('ex.untilEnd') }] : [])]}
    value={ed.regMode} label={t('ex.regUntil')} onchange={(v) => { ed.touch(); f.late = v === 'end'; ed.deadlineOn(v === 'date'); }} />
  {#if ed.regMode === 'end'}<p class="hint">{sw('ed.lateHint')}</p>
  {:else if !ed.lateOk}<p class="hint">{sw('ed.lateOnly')}</p>{/if}
  {#if ed.regMode === 'date'}
    <div class="two">
      <label class="fl" class:bad={ed.tried && err.reg}><span>{sw('ed.regDate')}</span><input type="date" bind:value={ed.f.regDate} /></label>
      <label class="fl" class:bad={ed.tried && err.reg}><span>{sw('ed.regTime')}</span><input type="time" bind:value={ed.f.regTime} /></label>
    </div>
    {#if ed.tried && err.reg}<p class="err">{err.reg}</p>{/if}
    <p class="hint">{sw('ed.deadlineHint')}</p>
  {/if}

{:else if page === 'who'}
  <!-- who it is for; "for first-years" is gone from the editor (an event that has it keeps it, sent back
       as it is), the phone is asked in "Questions at sign-up" -->
  {#if !f.partner && !ed.plain}
    <Group footnote={f.leaders ? sw('ed.leadersHint') : ed.initiative && !f.teamOnly && !ed.onAfisha ? sw('ed.noChannel') : undefined}>
      {#if ed.oversee}<Row icon={Globe} title={t('ex.who')} value={ed.whoVal} menu={whoMenu} />
      {:else}<Row icon={Globe} title={sw('ed.teamOnly')} accessory="switch" checked={f.teamOnly} onchange={(v) => (f.teamOnly = v)} />{/if}
      {#if f.leaders}<Row icon={Crown} title={t('ex.leadersFrom')} value={sw(LEAD[f.leadersFrom])} menu={leadMenu} />{/if}
      {#if f.teamOnly && ed.tagsRead}
        <Row icon={TagIcon} title={sw('ed.meetingWho')} menu={tagMenu}
          value={f.forBoard ? sw('ed.meetingBoard') : ed.tags.find((g) => g.id === f.meetingTag)?.name ?? sw('ed.meetingAll')} />
      {/if}
      <!-- a Head with a department calls only theirs: required puts their department back -->
      {#if f.teamOnly}<Row icon={CalendarCheck} title={sw('ed.meeting')} accessory="switch" checked={f.meeting} onchange={(v) => { f.meeting = v; if (v && ed.deptOnly) { f.meetingTag = ed.ownDepts.includes(f.meetingTag ?? -1) ? f.meetingTag : ed.ownDepts[0] ?? null; f.forBoard = false; } }} />{/if}
    </Group>
  {/if}
  {#if ed.school}<Group footnote={sw('ed.schoolOnlyHint')}>
    <Row icon={GraduationCap} title={sw('ed.schoolOnly', { school: nameOf(ed.school) })} accessory="switch" checked={ed.schoolOnly ?? !!ed.saved?.school} onchange={(v) => (ed.schoolOnly = v)} />
  </Group>{/if}

{:else if page === 'check'}
  {#if ed.kri.fromChat}
    <Group>
      <Row title={t('ex.who')} value={ed.audienceVal} />
      {#if ed.tickets}
        <Row title={t('ex.price')} value={ed.priceVal} />
        {#if f.paid}
          <Row title={sw('ed.payTo')} value={f.payTo} />
          <Row title={sw('ed.payPhone')} value={f.payPhone} accessory="chevron" onclick={() => ed.open('price')} />
        {/if}
        <Row title={sw('ed.seats')} value={ed.seatsVal} />
        <Row title={t('ex.regUntil')} value={ed.regVal} />
      {:else if f.partner}
        <Row title={sw('ed.partnerHost')} value={f.host} />
        <Row title={sw('ed.partnerLink')} value={f.link} accessory="chevron" onclick={() => ed.open('partner')} />
      {/if}
    </Group>
  {/if}
  {#if ed.found.length}
    <p class="sum">{tn('ex.found', ed.found.length)}</p>
    {#each ed.found as x (x.id)}
      <Notice tone={SERIOUS.has(x.id) ? 'warning' : 'neutral'} icon={SERIOUS.has(x.id) ? undefined : Sparkles} text={noteText(x)}
        action={fixable(x) ? { label: fixLabel(x), onclick: () => fix(ed, x) } : undefined} />
    {/each}
  {:else}
    <p class="okay"><CircleCheck size={20} />{t('ex.checkOk')}</p>
  {/if}
  <!-- the check's own way out: the action itself, at the end of what it found -->
  <div class="finish">
    <Button kind="primary" size="l" full loading={ed.busy === ed.goKind} onclick={() => { ed.only(); void submit(ed, ed.goKind); }}>
      {ed.found.length && ed.goKind !== 'send' ? t(ed.live ? 'ex.saveAnyway' : 'ex.publishAnyway') : ed.goLabel}</Button>
  </div>
{/if}

<style>
  .err { margin: calc(var(--s-2) * -1) var(--s-4) 0; font: 450 var(--fs-sub)/1.3 var(--font-text); color: var(--danger-text); }
  .hint { margin: 0 var(--s-4); font: 450 var(--fs-sub)/1.4 var(--font-text); font-style: normal; color: var(--text-3); }
  .lone { align-self: flex-start; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-2); }
  .btns { display: flex; gap: var(--s-2); }
  .sugt { font: 450 var(--fs-body)/1.45 var(--font-text); white-space: pre-line; }
  .sugb { justify-content: flex-end; margin-top: var(--s-1); }
  .sum { margin: 0 var(--s-1); font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--text-2); }
  .okay { display: flex; align-items: center; gap: var(--s-2); padding: var(--s-3) var(--s-1); font: 600 var(--fs-body)/1.3 var(--font-text); color: var(--success-text); }
  .finish { display: flex; flex-direction: column; gap: var(--s-2); margin-top: var(--s-2); }

  /* Field's look for the date and time inputs it can't take yet */
  .fl { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .fl > span { padding: 0 var(--s-4); font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
  .fl > input { width: 100%; min-width: 0; min-height: var(--ctl-l); padding: 0 var(--s-4); border-radius: var(--r-m); background: var(--fill); color: var(--text);
    font: 450 var(--fs-row)/1.35 var(--font-text); }
  .fl.bad > input { box-shadow: inset 0 0 0 1.5px var(--danger); }
</style>
