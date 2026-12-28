// Calling a casting off: only the news and the stories ask for it, so it stays out of the start.
import { api, type Post } from '../api';
import { t } from '../i18n/index.svelte';
import { haptic } from '../tg';
import { castingTap, data, loadNews, loadPublicPosts } from './data.svelte';
import { sheets } from './sheets';
import { say } from './ui.svelte';

/** The club calls a casting off, after a question: marked at once, back if the server says no; the post stays. */
export async function cancelCasting(p: Post): Promise<void> {
  const c = p.casting;
  if (!c || !(await sheets.ask({ title: t('casting.cancelAsk'), text: t('casting.cancelText'), ok: t('casting.cancel'), cancel: t('casting.keep'), danger: true }))) return;
  const strip = data.castings;
  c.cancelled = true; castingTap(); data.castings = strip.filter((x) => x.id !== p.id);
  haptic.warn();
  try {
    Object.assign(p, await api.cancelCasting(p.id)); // now it can also be deleted
    say(t('casting.cancelSay'), 'waving_hand_3d_default');
    void loadNews(); void loadPublicPosts(); // the other lists hold their own copies
  } catch { c.cancelled = false; data.castings = strip; haptic.error(); say(t('common.error'), 'warning_3d'); }
}
