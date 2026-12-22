// The people of the app (server logic/credits.py): my own answer to "name me next to what I gave?". The feature's own
// consent: a yes sends the version of the text the sheet showed and the latest answer the app saw (the server refuses a
// yes on top of anything newer); said again any time (the bot's link, Settings' switch).
import { api, ApiErr, type CreditItem, type CreditPerson, type Credits, type Id, type Lang } from './api';
import { data } from './state/data.svelte';
import { creditsAnswer } from './state/lists';
import { session } from './state/session.svelte';
import { say } from './state/ui.svelte';
import { t, i18n } from './i18n/index.svelte';
import { haptic } from './tg';

/** a line in the viewer's language (ours: all three are always written) */
export const lineOf = (i: CreditItem): string => i.text[i18n.lang as Lang] || i.text.ru;

/** The list as it stands after my no (the server's own rule): my cards, the Team's and the idea's included, gone, each of
 *  my lines a nameless row of its own. */
export function withoutMe(c: Credits, me: Id | undefined): void {
  if (me == null) return;
  const lone = (p: CreditPerson): CreditPerson[] => p.items.map((i) => ({ person: null, items: [i] }));
  const mine: CreditPerson[] = c.team.filter((p) => p.person.id === me);
  if (c.idea && c.idea.person?.id === me) { mine.push(c.idea); c.idea = { person: null, items: [] }; }
  c.team = c.team.filter((p) => p.person.id !== me);
  c.people = [...c.people.flatMap((p) => (p.person?.id === me ? lone(p) : [p])), ...mine.flatMap(lone)];
}

/** My answer; true once the server kept it. A yes shows only then (never before it is saved). A no hides me here at
 *  once: my name and face leave the list in the same frame, each of my lines a nameless row. Kept, refused or failed,
 *  the list is then read again and that read alone is shown (a yes from a sheet an answer has overtaken: `conflict`). */
export async function answerCredits(show: boolean): Promise<boolean> {
  const c = data.credits, me = session.me?.id;
  if (!c?.mine) return false;
  const { rev } = c.mine;
  void creditsAnswer(true);
  if (!show) {
    c.mine.consent = false;
    withoutMe(c, me);
  }
  let err: unknown = null;
  try { await api.creditsConsent(show, c.version, rev); } catch (e) { err = e; }
  if (!err && data.credits?.mine) data.credits.mine.consent = show; // what I just said, known without the list (the read may fail)
  await creditsAnswer(false);
  if (!err) { haptic.ok(); return true; }
  haptic.error();
  if (!(err instanceof ApiErr && err.code === 'conflict')) say(t('common.error'), 'warning_3d');
  return false;
}
