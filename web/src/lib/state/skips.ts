// Classes I won't go to: one class on one day, kept on this phone (the portal's timetable stays as it is); past days are dropped.
import type { ClassItem } from '../api';
import { t, subjectOf } from '../i18n/index.svelte';
import { say } from './ui.svelte';
import { session } from './session.svelte';
import { sheets } from './sheets';
import { haptic } from '../tg';
import { SvelteSet } from 'svelte/reactivity';
import { dayNo, nowTs } from '../time';
import { DRAFT_AGE, recovery } from './recovery';

// ---- classes I won't go to: one
// class on one day, kept on this phone (the portal's timetable stays as it is); past days are dropped ----
export const SKIP_KEY = 'kb-skip';
/** a class on a day (the local day number): the same subject at the same time is the same class. By its first name: the
 *  server keeps the names in the order their pages came, so a page in another language adds one and the key stays */
export const classKey = (day: number, c: ClassItem): string => `${day}|${c.begins}|${Object.values(c.names ?? {})[0] ?? c.subject}`;
export const skipped = new SvelteSet<string>();
export function loadSkipped(owner: string | null): void {
  try { localStorage.removeItem(SKIP_KEY); } catch { /* the old key has no known owner */ }
  const saved = recovery.read<unknown>(owner, SKIP_KEY, DRAFT_AGE);
  skipped.clear();
  if (Array.isArray(saved)) for (const key of saved) {
    if (typeof key === 'string' && Number(key.split('|')[0]) >= dayNo(nowTs())) skipped.add(key);
  }
}
export async function skipClass(key: string, c: ClassItem): Promise<void> {
  const owner = recovery.scope(), uid = session.me?.id;
  if (!session.verified || session.revoked || session.banned) return;
  if (skipped.has(key)) { skipped.delete(key); haptic.tap(); say(t('skip.back'), 'sparkles_3d'); }
  else {
    if (!(await sheets.ask({ title: t('skip.ask', { subject: subjectOf(c) }), text: t('skip.text'), ok: t('skip.ok'), cancel: t('skip.cancel') }))) return;
    if (recovery.scope() !== owner || session.me?.id !== uid || !session.verified) return;
    skipped.add(key); haptic.select(); say(t('skip.done'), 'spiral_calendar_3d');
  }
  recovery.write(owner, SKIP_KEY, JSON.stringify([...skipped]));
}
