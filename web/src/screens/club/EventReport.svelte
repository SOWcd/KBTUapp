<script lang="ts">
  // A club's event report (server logic/evreports.py, REPORTS), for Presidents, Vices and "reports" roles, with consent first.
  // Lists the department's team (all when unselected) and anyone marked; others are added by hand.
  // Members without consent are listed but never marked. Writes are optimistic and roll back on failure.
  import { onMount } from 'svelte';
  import { api, ApiErr, type EventReport, type Id, type ReportMark, type ReportMarkPatch, type ReportPerson } from '../../lib/api';
  import { close, say, type Overlay } from '../../lib/state/ui.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { withReportConsent } from '../../lib/reports';
  import { eventById } from '../../lib/state/data.svelte';
  import { t } from '../../lib/i18n/index.svelte';
  import { hit } from '../../lib/search';
  import { nameOf } from '../../lib/short';
  import { haptic } from '../../lib/tg';
  import { relDay, time } from '../../lib/time';
  import Sheet from '../../ui/Sheet.svelte';
  import ClipboardCheck from '@lucide/svelte/icons/clipboard-check';
  import Eraser from '@lucide/svelte/icons/eraser';
  import Avatar from '../../ui/Avatar.svelte';
  import Button from '../../ui/Button.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import SearchField from '../../ui/SearchField.svelte';
  import { menuAction } from '../../ui/menu';

  // org: the co-host's own report (the host's without it); on a co-hosted event the subtitle names whose it is
  let { overlay, id, org }: { overlay: Overlay; id: Id; org?: Id } = $props();
  const e = $derived(eventById(id));
  const club = $derived(e?.coHost ? (e.coHost.id === org ? e.coHost : e.org) : null);

  let saved = $state<EventReport | null>(null);
  type Apply = (report: EventReport) => EventReport;
  let pending = $state<Apply[]>([]);
  const r = $derived(saved && pending.reduce((report, apply) => apply(report), saved));
  let serial = Promise.resolve(true);
  // Keep newer taps visible while previous writes settle, including if one of those writes fails.
  function change(apply: Apply, send: () => Promise<EventReport>): Promise<boolean> {
    pending = [...pending, apply];
    return serial = serial.then(async () => {
      try {
        if (!saved) return false;
        saved = await send();
        return true;
      } catch (err) {
        if (err instanceof ApiErr && (err.code === 'forbidden' || err.message === 'not_started')) {
          saved = null;
          drafts = {};
          close(overlay.id);
        }
        haptic.error(); say(t('common.error'), 'warning_3d');
        return false;
      } finally {
        pending = pending.slice(1);
      }
    });
  }
  // the typed fields stay mine while marks come back from the server; a number input hands back a number (or null), kept as text
  let guests = $state('');
  let note = $state('');
  onMount(async () => {
    try {
      const x = await withReportConsent(() => api.eventReport(id, org));
      if (!x) { close(overlay.id); return; }
      saved = x; guests = x.guests == null ? '' : String(x.guests); note = x.note;
    } catch {
      say(t('common.error'), 'warning_3d');
      close(overlay.id);
    }
  });

  const MARKS: ReportMark[] = ['present', 'late', 'absent', 'excused'];
  const label = (s: ReportMark) => t(`evr.${s}`);
  const listed = (p: ReportPerson) => !!p.status || (p.team && (r?.dept == null || p.depts.includes(r.dept)));
  const list = $derived((r?.people ?? []).filter(listed));
  let adding = $state(false);
  let q = $state('');
  const unlisted = $derived((r?.people ?? []).filter((p) => p.team && !listed(p)));
  const rest = $derived(q.trim() ? unlisted.filter((p) => hit(q, [p.fullName, p.person.name])) : unlisted);

  let drafts = $state<Record<Id, string>>({});
  // Omitting status saves the comment draft; null clears the mark.
  async function savePerson(p: ReportPerson, status?: ReportMark | null) {
    const uid = p.person.id;
    const draft = drafts[uid];
    if (status === undefined && (draft == null || draft.trim() === p.comment)) return;
    haptic.tap();
    const patch: ReportMarkPatch = status === undefined ? { comment: draft.trim() } : { status };
    if (await change((report) => ({
      ...report, people: report.people.map((p) => p.person.id === uid
        ? { ...p, ...patch, comment: patch.status === null ? '' : patch.comment ?? p.comment }
        : p),
    }), () => api.eventReportMark(id, uid, patch, org)) && status == null && drafts[uid] === draft) delete drafts[uid];
  }
  const markMenu = (p: ReportPerson) => [
    ...(p.team && p.consent ? MARKS : []).map((s) => ({ label: label(s), checked: p.status === s, onselect: () => { if (p.status !== s) void savePerson(p, s); } })),
    ...(p.status ? [{ label: t('evr.clear'), icon: Eraser, destructive: true, onselect: async () => {
      if (p.team && p.consent || await sheets.ask({ title: t('evr.clear'), text: p.fullName, ok: t('evr.clear'), cancel: t('common.cancel'), danger: true })) {
        void savePerson(p, null);
      }
    } }] : []),
  ];

  function editComment(uid: Id, field: HTMLTextAreaElement) {
    const chars = Array.from(field.value);
    if (chars.length > 300) field.value = chars.slice(0, 300).join('');
    drafts[uid] = field.value;
  }

  const deptMenu = $derived([...(r?.depts ?? []), { id: null, name: t('evr.deptNone') }].map(({ id: dept, name }) => ({
    label: name, checked: (r?.dept ?? null) === dept, onselect: () => {
      if (!r || r.dept === dept) return;
      haptic.select();
      void change((report) => ({ ...report, dept }), () => api.eventReportSave(id, { dept }, org));
    },
  })));

  const count = $derived(guests.trim() === '' ? null : Number(guests));
  const bad = $derived(count != null && !(Number.isInteger(count) && count >= 0 && count <= 100000));
  const dirty = $derived(!!r && (count !== r.guests || note.trim() !== r.note));
  let busy = $state(false);
  async function save() {
    if (!r || bad || busy) return;
    const patch = { guests: count, note: note.trim() };
    busy = true;
    if (await change((report) => ({ ...report, ...patch }), () => api.eventReportSave(id, patch, org))) {
      haptic.ok(); say(t('evr.saved'), 'sparkles_3d');
    }
    busy = false;
  }
  const when = (ts: number) => `${relDay(ts)}, ${time(ts)}`;
  const byline = $derived(!r?.filledAt ? '' : [
    r.filledBy && t('evr.filled', { who: r.filledBy.name, when: when(r.filledAt) }),
    r.editedAt && r.editedAt !== r.filledAt && r.editedBy && t('evr.edited', { who: r.editedBy.name, when: when(r.editedAt) }),
  ].filter(Boolean).join('\n'));
</script>

<Sheet {overlay} icon={ClipboardCheck} full title={t('cap.eventReport')}>
  {#if e}<p class="t-foot sub">{e.title} · {relDay(e.startsAt)}{club ? ` · ${nameOf(club)}` : ''}</p>{/if}
  {#if r}
    <div class="pg">
      {#if r.depts.length}
        <Group><Row title={t('evr.dept')} value={r.depts.find((d) => d.id === r?.dept)?.name ?? t('evr.deptNone')} menu={deptMenu} /></Group>
      {/if}

      <Group caption={t('evr.team')} footnote={list.some((p) => p.team && p.consent) ? t('evr.tapPresent') : undefined}>
        {#each list as p (p.person.id)}
          {@const action = menuAction(markMenu(p), { label: t('evr.markFor', { who: p.fullName }), align: 'end' })}
          <div class="member">
            <div class={['member-mark', { present: p.status === 'present' }]}>
              <div class="member-name">
                <Row title={p.fullName} subtitle={p.team ? undefined : t('evr.left')}
                  value={p.status ? (p.status === 'present' ? `+1 · ${label(p.status)}` : label(p.status)) : p.consent ? '+1' : t('evr.noConsent')}
                  onclick={p.team && p.consent ? () => savePerson(p, p.status === 'present' ? null : 'present') : undefined}>
                  {#snippet lead()}<Avatar person={p.person} size={30} tappable={false} />{/snippet}
                </Row>
              </div>
              {#if action}<button type="button" class="options" aria-haspopup={action.haspopup}
                aria-label={action.haspopup ? action.label : `${action.label} · ${p.fullName}`} onclick={action.run}>{#if action.icon}<action.icon size={20} />{/if}</button>{/if}
            </div>
            {#if p.team && p.status && p.consent}
              <div class="comment">
                <textarea rows="2" aria-label={t('evr.commentFor', { who: p.fullName })} placeholder={t('evr.commentPh')}
                  value={drafts[p.person.id] ?? p.comment} oninput={(event) => editComment(p.person.id, event.currentTarget)}></textarea>
                {#if drafts[p.person.id] != null && drafts[p.person.id].trim() !== p.comment}
                  <Button kind="tinted" size="s" onclick={() => savePerson(p)}>{t('common.save')}</Button>
                {/if}
              </div>
            {:else if p.comment}
              <p class="comment comment-text t-foot">{p.comment}</p>
            {/if}
          </div>
        {:else}
          <Row dense title={t('evr.nobody')} />
        {/each}
        {#if unlisted.length}
          <Row tone="add" title={t('evr.add')} accessory="disclosure" open={adding} onclick={() => { haptic.select(); adding = !adding; }} />
        {/if}
      </Group>
      {#if adding}
        {#if r.people.length > 8}<SearchField bind:value={q} placeholder={t('evr.find')} />{/if}
        <Group>
          {#each rest as p (p.person.id)}
            {#snippet add()}<Button kind="tinted" size="s" onclick={() => savePerson(p, 'present')}>{label('present')}</Button>{/snippet}
            <Row dense title={p.fullName} trailing={p.consent ? add : undefined} value={p.consent ? undefined : t('evr.noConsent')}>
              {#snippet lead()}<Avatar person={p.person} size={30} tappable={false} />{/snippet}
            </Row>
          {/each}
        </Group>
      {/if}

      <Group caption={t('evr.guests')}>
        <Row title={t('evr.signed')} value={String(r.signed)} />
        <Row title={t('evr.scanned')} value={String(r.came)} />
      </Group>
      <div class="form">
        <Field label={t('evr.counted')} type="number" inputmode="numeric"
          bind:value={() => guests, (v) => (guests = v == null ? '' : String(v))} error={bad ? t('common.error') : undefined} />
        <Field label={t('evr.note')} placeholder={t('evr.notePh')} multiline rows={3} maxlength={1000} bind:value={note} />
        <div class="fa"><Button kind="primary" size="s" loading={busy} disabled={!dirty || bad} onclick={save}>{t('common.save')}</Button></div>
        {#if byline}<p class="t-foot by">{byline}</p>{/if}
      </div>
    </div>
  {/if}
</Sheet>

<style>
  .sub { margin: 2px var(--s-1) 0; }
  .pg { display: flex; flex-direction: column; gap: var(--gap-group); margin-top: var(--s-4); }
  .form { display: flex; flex-direction: column; gap: var(--s-3); }
  .fa { display: flex; gap: var(--s-2); }
  .by { margin: 0 var(--s-1); white-space: pre-line; }
  .member + .member { border-top: 0.5px solid var(--separator); }
  .member-mark { display: flex; align-items: stretch; }
  .member-name { flex: 1; min-width: 0; }
  .present .member-name :global(.val) { color: var(--accent); }
  .options { display: grid; width: 44px; flex: none; min-height: 44px; place-items: center; color: var(--text-2); }
  .comment { display: flex; align-items: center; gap: var(--s-2); padding: 0 var(--s-3) var(--s-3); }
  .comment-text { display: block; white-space: pre-wrap; overflow-wrap: anywhere; }
  .comment textarea { flex: 1; width: 100%; min-width: 0; resize: none; padding: var(--s-2) var(--s-3); border-radius: var(--r-m);
    background: var(--fill); color: var(--text); font: 450 var(--fs-row)/1.35 var(--font-text); }
  .comment textarea::placeholder { color: var(--text-3); }
  .comment textarea:focus { box-shadow: var(--field-focus); }
</style>
