<script lang="ts">
  import FileText from '@lucide/svelte/icons/file-text';
  import { untrack } from 'svelte';
  import { CV_LEVELS, CV_POPULAR_LANGUAGES, cw, cvLanguageName } from '../../lib/i18n/cv';
  import { cvProgramName } from '../../lib/i18n/cvPrograms';
  import { t } from '../../lib/i18n/index.svelte';
  import { schoolOf } from '../../lib/short';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Chip from '../../ui/Chip.svelte';
  import Field from '../../ui/Field.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Sheet from '../../ui/Sheet.svelte';
  import { singleAction } from '../../ui/guard';
  import { ADD, FIELDS, cvMonth, type CvEntry, type CvField, type CvForm } from './cv';
  import CvDatePicker from './CvDatePicker.svelte';
  import CvLanguagePicker from './CvLanguagePicker.svelte';
  import CvProgramPicker from './CvProgramPicker.svelte';

  let { overlay, owner, form, initial, onsave, onremove, usedLanguages = [] }: {
    overlay: Overlay; owner: number; form: CvForm; initial: CvEntry;
    onsave: (entry: CvEntry) => void; onremove?: () => void; usedLanguages?: readonly string[];
  } = $props();
  let values = $state(untrack(() => ({ ...initial })));
  let fields = $state<HTMLFormElement>();
  const mine = $derived(session.me?.id === owner && !!session.me.student);
  const valid = $derived((values.kbtu || !!values[FIELDS[form][0]]?.trim()) && !usedLanguages.includes(values.language ?? ''));
  const popular = $derived([...new Set<string>([...CV_POPULAR_LANGUAGES, ...(values.language ? [values.language] : [])])]);
  const heading = $derived(form === 'basics' ? 'basics' : onremove ? 'edit' : ADD[form]);
  $effect(() => { if (!mine) close(overlay.id); });

  function save() {
    if (!mine || overlay.closing || !valid || (fields && !fields.reportValidity())) return;
    const entry: CvEntry = values.kbtu ? { kbtu: true } : {};
    if (values.kbtuProgram) entry.kbtuProgram = values.kbtuProgram;
    if (values.periodStart) entry.periodStart = values.periodStart;
    if (values.periodEnd) entry.periodEnd = values.periodEnd;
    for (const field of FIELDS[form]) {
      const value = values[field]?.trim();
      if (value) entry[field] = value;
    }
    onsave(entry);
    close(overlay.id);
  }

  const remove = singleAction(async () => {
    if (await sheets.ask({ title: cw('remove'), ok: cw('remove'), cancel: t('common.cancel'), danger: true }) && mine && !overlay.closing) {
      onremove?.();
      close(overlay.id);
    }
  });

  function pickLanguage(language: string) {
    if (!mine || overlay.closing || usedLanguages.includes(language)) return;
    values.language = language;
  }

  function pickLevel(level: string) {
    haptic.select();
    values.level = values.level === level ? '' : level;
  }

  function selectProgram() {
    const preferred = schoolOf(session.me?.student?.school)?.slug;
    open(CvProgramPicker, { owner, preferred, selected: values.kbtuProgram, onpick: (id) => {
      if (!mine || overlay.closing) return;
      values.kbtuProgram = id;
      values.qualification = cvProgramName(id);
    } }, undefined, 'cv-kbtu-program');
  }

  function pickDate(ending: boolean) {
    const field = ending ? 'periodEnd' : 'periodStart';
    const other = ending ? values.periodStart : values.periodEnd;
    open(CvDatePicker, { owner, ending, initial: values[field], other, onpick: (date) => {
      if (!mine || overlay.closing) return;
      values[field] = date;
      values.period = undefined;
    } }, undefined, 'cv-date');
  }

  function fieldValue(field: CvField) {
    if (field === 'qualification' && values.kbtuProgram) return cvProgramName(values.kbtuProgram) ?? '';
    return values[field] ?? '';
  }

  function setField(field: CvField, value: string) {
    values[field] = value;
    if (field === 'qualification') values.kbtuProgram = undefined;
  }
</script>

<Sheet {overlay} title={cw('title')} heading={cw(heading)} icon={FileText}>
  {#if mine}
    <div class="fields">
      {#if form === 'languages'}
        <Group caption={cw('language')}>
          {#each popular as code (code)}
            <Row title={cvLanguageName(code)} accessory="check" checked={values.language === code} disabled={usedLanguages.includes(code)}
              onclick={() => { haptic.select(); pickLanguage(code); }} />
          {/each}
          <Row title={cw('allLanguages')} accessory="chevron"
            onclick={() => open(CvLanguagePicker, { owner, selected: values.language ?? '', used: usedLanguages, onpick: pickLanguage }, undefined, 'cv-languages')} />
        </Group>
        <Group caption={cw('level')}>
          <div class="levels" role="group" aria-label={cw('level')}>
            {#each CV_LEVELS as level (level)}
              <Chip full selected={values.level === level} onclick={() => pickLevel(level)}>{level}</Chip>
            {/each}
            <div class="native"><Chip full selected={values.level === 'native'} onclick={() => pickLevel('native')}>{cw('native')}</Chip></div>
          </div>
        </Group>
      {:else}
        {#if values.kbtu}
          <p class="fs-card">{cw('kbtu')}</p>
          <Group><Row title={cw('chooseProgram')} accessory="chevron" onclick={selectProgram} /></Group>
        {/if}
        <form class="fields" bind:this={fields} onsubmit={(event) => { event.preventDefault(); save(); }}>
          {#each FIELDS[form] as field (field)}
            {#if field !== 'period' && (field !== 'institution' || !values.kbtu)}
              <Field label={cw(field)} bind:value={() => fieldValue(field), (value) => setField(field, value)} multiline={field === 'description'}
                type={field === 'email' ? 'email' : field === 'phone' ? 'tel' : 'text'}
                maxlength={field === 'description' ? 800 : 160} />
            {/if}
          {/each}
        </form>
        {#if form === 'education' || form === 'experience'}
          <Group caption={cw('period')} footnote={values.period}>
            <Row title={cw('startDate')} value={cvMonth(values.periodStart)} accessory="chevron" onclick={() => pickDate(false)} />
            <Row title={cw('endDate')} value={cvMonth(values.periodEnd)} accessory="chevron" onclick={() => pickDate(true)} />
          </Group>
        {/if}
      {/if}
      {#if onremove}<div><Button kind="destructive" onclick={remove}>{cw('remove')}</Button></div>{/if}
    </div>
  {/if}
  {#snippet footer()}
    <Button kind="primary" size="l" full disabled={!valid || !mine} onclick={save}>{t('common.save')}</Button>
  {/snippet}
</Sheet>

<style>
  .fields { display: grid; gap: var(--s-3); }
  div.fields { padding-block: var(--s-2); }
  .fields > p { padding: 0 var(--s-4); }
  .levels { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--s-2); padding: var(--s-3); }
  .native { grid-column: 1 / -1; }
</style>
