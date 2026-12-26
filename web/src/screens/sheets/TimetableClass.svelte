<script lang="ts">
  // One class on the check screen: what the picture said, each field to correct (the ones to look at ringed), or a new
  // one. "Done" waits for a name, a day and an end after its start.
  import { untrack } from 'svelte';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import type { DraftClass } from '../../lib/api';
  import { dayName } from '../../lib/classes';
  import { t } from '../../lib/i18n/index.svelte';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Field from '../../ui/Field.svelte';
  import DateField from '../../ui/DateField.svelte';
  import Button from '../../ui/Button.svelte';

  type Props = { overlay: Overlay; item?: DraftClass; onsave: (c: DraftClass) => void; ondelete?: () => void };
  let { overlay, item, onsave, ondelete }: Props = $props();
  const f = $state(untrack(() => ({ subject: item?.subject ?? '', weekday: item?.weekday ?? null, begins: item?.begins ?? '', ends: item?.ends ?? '',
    kind: item?.kind ?? null, room: item?.room ?? '', teacher: item?.teacher ?? '' })));
  const KINDS = ['lecture', 'practice', 'lab'] as const;
  const look = (k: DraftClass['check'][number]) => (item?.check.includes(k) ? t('tt.check') : undefined);
  const ready = $derived(!!f.subject.trim() && !!f.weekday && !!f.begins && f.ends > f.begins);
  function save() {
    onsave({ subject: f.subject.trim(), weekday: f.weekday, begins: f.begins, ends: f.ends, kind: f.kind, room: f.room.trim() || null, teacher: f.teacher.trim() || null, check: [] });
    close(overlay.id);
  }
</script>

<Sheet {overlay} tall title={t('tt.class')} icon={CalendarDays}>
  <div class="form">
    <Field label={t('tt.subject')} bind:value={f.subject} maxlength={120} error={look('subject')} />
    <Group>
      <Row title={t('tt.day')} value={f.weekday ? dayName(f.weekday) : look('day')} invalid={!f.weekday || !!look('day')}
        menu={[1, 2, 3, 4, 5, 6].map((d) => ({ label: dayName(d), checked: f.weekday === d, onselect: () => (f.weekday = d) }))} />
      <Row title={t('tt.kind')} value={KINDS.filter((k) => k === f.kind).map((k) => t(`list.kind.${k}Long`))[0]}
        menu={KINDS.map((k) => ({ label: t(`list.kind.${k}Long`), checked: f.kind === k, onselect: () => (f.kind = k) }))} />
    </Group>
    <div class="times">
      <DateField label={t('tt.begins')} type="time" bind:value={f.begins} bad={!f.begins || !!look('time')} />
      <DateField label={t('tt.ends')} type="time" bind:value={f.ends} bad={!f.ends || f.ends <= f.begins || !!look('time')} />
    </div>
    <Field label={t('tt.room')} bind:value={f.room} maxlength={40} error={look('room')} />
    <Field label={t('tt.teacher')} bind:value={f.teacher} maxlength={80} error={look('teacher')} />
    {#if ondelete}<Group><Row tone="destructive" title={t('tt.del')} onclick={() => { ondelete(); close(overlay.id); }} /></Group>{/if}
  </div>
  {#snippet footer()}<Button kind="primary" size="l" full disabled={!ready} onclick={save}>{t('tt.done')}</Button>{/snippet}
</Sheet>

<style>
  .form { display: flex; flex-direction: column; gap: var(--gap-group); }
  .times { display: grid; grid-template-columns: 1fr 1fr; gap: var(--s-3); }
</style>
