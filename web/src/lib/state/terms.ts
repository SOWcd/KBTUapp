// The iPhone app's one-time "I accept the Terms", for an account Sign in with Apple made, before its first post or
// comment (App Store 1.2). The server keeps the date and the version and refuses a write without it (logic/apple.py).
import { api } from '../api';
import { ApiErr } from '../api/errors';
import { i18n, t } from '../i18n/index.svelte';
import { haptic } from '../tg';
import { session } from './session.svelte';
import { sheets } from './sheets';
import { say } from './ui.svelte';

let asking: Promise<boolean> | null = null; // one question, however many taps wait for its answer

/** Asks for the yes and saves it; false: the person said no, or it wasn't saved. */
export const askTerms = (): Promise<boolean> => (asking ??= ask().finally(() => { asking = null; }));
async function ask(): Promise<boolean> {
  if (!await sheets.ask({ title: t('terms.title'), text: t('terms.text'), ok: t('terms.ok'), cancel: t('common.cancel'),
    link: { label: t('login.terms'), url: `${location.origin}/terms?lang=${i18n.lang}` } })) return false;
  try { await api.acceptTerms(session.policy); } catch (e) {
    haptic.error(); say(e instanceof ApiErr && e.message === 'consent' ? t('login.reopen') : t('common.error'), 'warning_3d');
    return false;
  }
  session.terms = false; session.termsBy = session.me?.id ?? null;
  return true;
}

/** Before the writing starts: runs `go` at once when nothing is asked, else after the yes; `no`: no yes. A write that asks
 *  nothing beforehand is asked by the server's refusal (client.ts call). */
export function withTerms(go: () => void, no?: () => void): void {
  if (!session.terms) return go();
  void askTerms().then((yes) => (yes ? go() : no?.()));
}
