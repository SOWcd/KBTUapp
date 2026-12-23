// A club's word on a member (server logic/marks.py): the qualities' names, the line an application shows, and its own
// consent (marks.CONSENT): asked once, after an application went in, so a "no" never holds an application up.
import { api, type Id, type MarkNote, type MyMark, type Quality } from './api';
import { sheets } from './state/sheets';
import { i18n, t } from './i18n/index.svelte';
import { cw } from './i18n/club';

export const qualityName = (q: Quality): string => cw(`qual.${q}`);

/** "FACES notes: responsibility, languages" */
export const noteLine = (n: MarkNote): string =>
  cw('qual.line', { club: n.club, list: n.marks.map((q) => qualityName(q).toLocaleLowerCase(i18n.lang)).join(', ') });

/** my shown marks as the lines a club I apply to would read */
export function myLines(marks: MyMark[]): string[] {
  const by = new Map<Id, MarkNote>();
  for (const x of marks) if (!x.hidden) {
    const n = by.get(x.org.id) ?? { org: x.org.id, club: x.org.abbr || x.org.name, marks: [] };
    n.marks.push(x.quality); by.set(x.org.id, n);
  }
  return [...by.values()].map(noteLine);
}

/** after an application: never answered and something to show, the ask with exactly those lines; closed unanswered asks next time */
export async function askMarks(): Promise<void> {
  try {
    const m = await api.myMarks(), lines = myLines(m.marks);
    if (m.shown !== null || !lines.length) return;
    const yes = await sheets.choose({ title: cw('qual.askTitle'), facts: lines, text: cw('qual.askText'), ok: cw('qual.askYes'), cancel: cw('qual.askNo'), even: true,
      link: { label: t('set.policy'), url: `${location.origin}/privacy?lang=${i18n.lang}` } });
    if (yes !== null) await api.showMarks(yes);
  } catch { /* asked again after the next one */ }
}
