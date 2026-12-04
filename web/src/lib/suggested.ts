// An organizer's guest list has what my profile lacks (a phone, a school, a year): asked once as a launch moment (App),
// whatever the answer; only a yes saves it (server logic/phonesuggest.py). Back or a tap outside is a no. A launch whose
// answer never got through asks again. Its own chunk, fetched only for someone with a suggestion waiting.
import { api } from './api';
import { lw } from './i18n/suggested';
import { t } from './i18n/index.svelte';
import { schoolShort } from './short';
import { session } from './state/session.svelte';
import { sheets } from './state/sheets';
import { say } from './state/ui.svelte';
import { haptic } from './tg';

export async function askSuggested(): Promise<void> {
  const s = session.me?.suggested;
  if (!s) return;
  const rest = [s.school && schoolShort(s.school), s.course && t('person.course', { n: s.course })].filter(Boolean).join(' · ');
  const yes = await sheets.ask({ title: lw(rest ? 'all' : 'phone'), facts: [s.phone, rest].filter((x): x is string => !!x),
    text: lw('text', { event: s.event }), ok: lw('yes'), cancel: lw(rest ? 'noAll' : 'no') });
  try {
    const me = await api.answerSuggested(s.id, yes);
    if (session.me) session.me = { ...session.me, ...me };
    if (yes) { haptic.ok(); say(lw('saved'), 'sparkles_3d'); }
  } catch { if (yes) { haptic.error(); say(t('common.error'), 'warning_3d'); } }
}
