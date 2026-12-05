<script lang="ts">
  import BookOpen from '@lucide/svelte/icons/book-open';
  import Notice from '../../ui/Notice.svelte';
  import { type EventCard } from '../../lib/api';
  import { data } from '../../lib/state/data.svelte';
  import { t, subjectOf } from '../../lib/i18n/index.svelte';
  import { parts, at, duration, multiDay } from '../../lib/time';

  let { e }: { e: EventCard } = $props();

  // the student's classes around the event that day: the last one before, any that overlap, the first one
  // after — so they see at once whether they make it
  const day = $derived.by(() => {
    if (!e || !data.schedule.length || multiDay(e.startsAt, e.endsAt)) return null; // days of it: no one day's classes to weigh
    const p = parts(e.startsAt);
    const on = (hm: string) => { const [h, m] = hm.split(':').map(Number); return at(p.y, p.m, p.d, h, m); };
    const cls = data.schedule.filter((c) => c.weekday === (p.wd || 7)).map((c) => ({ c, b: on(c.begins), en: on(c.ends) }));
    const end = e.endsAt ?? e.startsAt + 1;
    const clash = cls.filter((x) => x.b < end && x.en > e.startsAt).sort((a, b) => a.b - b.b);
    const before = cls.filter((x) => x.en <= e.startsAt).sort((a, b) => b.en - a.en)[0];
    const after = cls.filter((x) => x.b >= end).sort((a, b) => a.b - b.b)[0];
    return before || clash.length || after ? { before, clash, after } : null;
  });
</script>

{#if day}
    <Notice tone={day.clash.length ? 'warning' : 'neutral'} icon={BookOpen} title={t('day.title')}>
      {#if day.before}<p class="fs-body">{t('day.before', { subject: subjectOf(day.before.c), end: day.before.c.ends, gap: duration(e.startsAt - day.before.en) })}</p>{/if}
      {#each day.clash as x (x.c.begins + x.c.subject)}<p class="fs-body warn">{t('day.clash', { subject: subjectOf(x.c), from: x.c.begins, to: x.c.ends })}</p>{/each}
      {#if day.after}<p class="fs-body">{e.endsAt ? t('day.after', { subject: subjectOf(day.after.c), from: day.after.c.begins, gap: duration(day.after.b - e.endsAt) }) : t('day.afterOpen', { subject: subjectOf(day.after.c), from: day.after.c.begins })}</p>{/if}
    </Notice>
{/if}

<style>
  .warn { color: var(--warning-text); font-weight: 600; }
</style>
