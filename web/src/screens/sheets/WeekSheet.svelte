<script lang="ts">
  // My whole week of classes (Profile's row, the class card on Home; the bot's "check them in the app"): a day a
  // block, each class its times, kind, room and teacher, as the portal had them. A new one from the portal replaces it;
  // the last row deletes it. No week yet: one row that adds it, and nothing else asks. My finals lead in their days. Its languages under the week: the portal's page sent again in another one adds its names
  // (only what the student sends, no translation).
  import { onMount } from 'svelte';
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import CalendarPlus from '@lucide/svelte/icons/calendar-plus';
  import GraduationCap from '@lucide/svelte/icons/graduation-cap';
  import type { ClassItem } from '../../lib/api';
  import { close, open, type Overlay } from '../../lib/state/ui.svelte';
  import { data, dropSchedule, loadSchedule } from '../../lib/state/data.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, tn, subjectOf, LANGS, LANG_FULL } from '../../lib/i18n/index.svelte';
  import { lessonKind } from '../../lib/i18n/subjects';
  import { nowTs } from '../../lib/time';
  import { dayName, myFinals, weekNow } from '../../lib/classes';
  import { openFinals } from '../../lib/uninet';
  import { areaOn, session } from '../../lib/state/session.svelte';
  import { sw } from '../../lib/i18n/spring';
  import Sheet from '../../ui/Sheet.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import EmptyState from '../../ui/EmptyState.svelte';
  import ScheduleHowTo from './ScheduleHowTo.svelte';
  import { loadSubjects, subj, subjIndex, subjReady } from '../../lib/state/subjects.svelte';
  import { subjectOf as cardOf } from '../../lib/subjects';

  let { overlay }: { overlay: Overlay } = $props();
  let now = $state(nowTs()); // left open across the term's switch, the old week goes
  onMount(() => {
    void loadSchedule(true); // a new page sent to the bot a moment ago (the app's own refresh waits for 30 s away)
    const id = setInterval(() => (now = nowTs()), 30_000);
    return () => clearInterval(id);
  });
  if (subjReady()) void loadSubjects(); // with the app already, mostly: its classes open their cards
  // the week it had stays put while the sheet slides away after "Delete" (the store is empty at once, for the others)
  let shown: ClassItem[] = [];
  const days = $derived.by(() => {
    if (!overlay.closing) shown = weekNow(data.schedule, now);
    return [1, 2, 3, 4, 5, 6, 7].map((wd) => ({ wd, list: shown.filter((c) => c.weekday === wd) })).filter((d) => d.list.length);
  });
  // the languages it has names in: those at least half its classes have (as the bot counts them, logic.sched_langs)
  const langs = $derived.by(() => { const all = days.flatMap((d) => d.list); return LANGS.filter((l) => 2 * all.filter((c) => c.names?.[l]).length >= all.length); });
  async function drop() {
    if (!(await sheets.ask({ title: t('sched.delAsk'), text: t('sched.delText'), ok: t('cm.delete'), cancel: t('common.cancel'), danger: true }))) return;
    close(overlay.id);
    void dropSchedule();
  }
</script>

<Sheet {overlay} tall title={t('sched.weekTitle')} icon={CalendarDays}>
  <div class="week">
    {#if myFinals(nowTs())}<Group><Row icon={GraduationCap} title={t('uni.finals')} accessory="external" onclick={openFinals} /></Group>{/if}
    {#each days as d (d.wd)}
      <Group caption={dayName(d.wd)}>
        {#each d.list as c, i (i)}
          {@const lk = lessonKind(c.kind)}
          {@const card = subjReady() ? cardOf(c, subjIndex()) : undefined}
          {@const reviews = card ? subj.all?.reviews?.[card.id] : 0}
          <!-- a class with its subject's card: a tap opens it (its reviews, who's looking for study partners) -->
          <Row dense title={subjectOf(c)} subtitle={[lk ? t(`list.kind.${lk}Long`) : c.kind, c.room, c.teacher].filter(Boolean).join(' · ')}
            value={reviews ? tn('rv.n', reviews) : undefined} accessory={card ? 'chevron' : 'none'} onclick={card ? () => sheets.subject(card.id) : undefined}>
            {#snippet lead()}<span class="tm num"><b>{c.begins}</b><small>{c.ends}</small></span>{/snippet}
          </Row>
        {/each}
      </Group>
    {:else}
      {#if session.me?.student && data.scheduleReady}
        <Group><Row icon={CalendarPlus} title={t('sched.cardTitle')} subtitle={t('sched.howLead')} accessory="chevron" onclick={() => sheets.schedHowTo()} /></Group>
      {:else}
        <EmptyState icon={CalendarDays} text={t('sched.none')} />
      {/if}
    {/each}
    {#if days.length}<Group footnote={days.length && langs.length ? t('sched.langs', { langs: langs.map((l) => LANG_FULL[l]).join(', ') }) : undefined}>
      {#if days.length && langs.length < LANGS.length}<Row tone="action" title={t('sched.addLang')} onclick={() => open(ScheduleHowTo, { addLang: true })} />{/if}
      <Row tone="action" title={t('sched.update')} onclick={() => sheets.schedHowTo()} />
    </Group>{/if}
    <!-- the spring builder, while the server has it on: one quiet row into its own lazy screen, for students, not staff (the server says need_student to them) -->
    {#if areaOn('springBuilder') && session.me?.student && !session.me.student.studentId.startsWith('staff') && session.me.student.consent !== 'staff'}<Group><Row title={sw('entry')} accessory="chevron" onclick={() => sheets.spring()} /></Group>{/if}
    <!-- a past term's week, no longer shown, can still be deleted -->
    {#if days.length || data.schedule.length}<Group><Row tone="destructive" title={t('sched.del')} onclick={drop} /></Group>{/if}
  </div>
</Sheet>

<style>
  .week { display: flex; flex-direction: column; gap: var(--gap-group); }
  .tm { width: 46px; display: flex; flex-direction: column; gap: 2px; }
  .tm b { font: 700 var(--fs-body)/1.2 var(--font-text); }
  .tm small { font: 450 var(--fs-sub)/1.2 var(--font-text); color: var(--text-3); }
</style>
