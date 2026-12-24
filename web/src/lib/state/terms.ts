// The iPhone app's one-time "I accept the Terms", for an account Sign in with Apple made, before its first post or
// comment (App Store 1.2). The server keeps the date and the version and refuses a write without it (logic/apple.py).
import { api } from '../api';
import { ApiErr } from '../api/errors';
import { i18n, t } from '../i18n/index.svelte';
import { haptic } from '../tg';
import { session } from './session.svelte';
import { sheets } from './sheets';
import { say } from './ui.svelte';

/** Runs `go` at once when nothing is asked, else after the yes; `no`: the person said no, or it wasn't saved. */
export function withTerms(go: () => void, no?: () => void): void {
  if (!session.terms) return go();
  void sheets.ask({ title: t('terms.title'), text: t('terms.text'), ok: t('terms.ok'), cancel: t('common.cancel'),
    link: { label: t('login.terms'), url: `${location.origin}/terms?lang=${i18n.lang}` } }).then(async (yes) => {
    if (!yes) return no?.();
    try { await api.acceptTerms(session.policy); } catch (e) {
      haptic.error(); say(e instanceof ApiErr && e.message === 'consent' ? t('login.reopen') : t('common.error'), 'warning_3d');
      return no?.();
    }
    session.terms = false;
    go();
  });
}
