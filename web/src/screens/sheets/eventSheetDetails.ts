import type { ClassItem, EventCard, MeetingAnswer } from '../../lib/api';
import type { Key } from '../../lib/i18n/index.svelte';
import { at, multiDay, parts } from '../../lib/time';

// the student's classes around the event that day: the last one before, any that overlap, the first one
// after — so they see at once whether they make it
export function classesAroundEvent(e: EventCard | null, schedule: ClassItem[]) {
  if (!e || !schedule.length || multiDay(e.startsAt, e.endsAt)) return null; // days of it: no one day's classes to weigh
  const p = parts(e.startsAt);
  const on = (hm: string) => { const [h, m] = hm.split(':').map(Number); return at(p.y, p.m, p.d, h, m); };
  const cls = schedule.filter((c) => c.weekday === (p.wd || 7)).map((c) => ({ c, b: on(c.begins), en: on(c.ends) }));
  const end = e.endsAt ?? e.startsAt + 1;
  const clash = cls.filter((x) => x.b < end && x.en > e.startsAt).sort((a, b) => a.b - b.b);
  const before = cls.filter((x) => x.en <= e.startsAt).sort((a, b) => b.en - a.en)[0];
  const after = cls.filter((x) => x.b >= end).sort((a, b) => a.b - b.b)[0];
  return before || clash.length || after ? { before, clash, after } : null;
}

export function groupMeetingAnswers(meet: MeetingAnswer[] | null, over: boolean) {
  if (!meet) return [];
  const excused = (a: MeetingAnswer) => a.answer === 'no' && !!a.note;
  const groups: [Key, MeetingAnswer[]][] = over
    ? [['meet.came', meet.filter((a) => a.came)], ['meet.excused', meet.filter((a) => !a.came && excused(a))], ['meet.missed', meet.filter((a) => !a.came && !excused(a))]]
    : [['meet.yes', meet.filter((a) => a.answer === 'yes')], ['meet.no', meet.filter((a) => a.answer === 'no')], ['meet.none', meet.filter((a) => a.answer === 'none')]];
  return groups.filter(([, list]) => list.length);
}
