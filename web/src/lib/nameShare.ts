// The creator's contacts (server logic/nameshare.py, its own consent): my KBTU name, and the phone only if Telegram's own
// dialog shares it, so the app's creator can save me in his phone. Asked once, at the first "write to the creator"
// (two equal answers, either one opens the chat; a close without answering opens nothing and asks again next time);
// switched later in Settings → Privacy, where off clears the phone too.
import { api } from './api';
import { session } from './state/session.svelte';
import { sheets } from './state/sheets';
import { i18n, t } from './i18n/index.svelte';
import { openLink, requestContact } from './tg';

const CONSENT = 'ns1'; // the server's nameshare.CONSENT: the words of ns.ask and ns.row
const CREATOR = 'https://t.me/Sowers';

/** yes asks Telegram for the phone (kept only if confirmed there and the server finds it signed and mine); no and off clear it */
export async function setNameShare(on: boolean): Promise<void> {
  if (!on) { session.me = await api.nameShare({ on }); return; }
  const contact = await requestContact();
  try { session.me = await api.nameShare({ on, consent: CONSENT, ...(contact ? { contact } : {}) }); }
  catch (e) { if (!contact) throw e; session.me = await api.nameShare({ on, consent: CONSENT }); } // a contact refused: the name alone
}

/** Settings → About's "write to the creator": the question first, once */
export async function writeCreator(): Promise<void> {
  if (session.me?.nameShare === null) {
    const yes = await sheets.choose({ title: t('ns.ask'), ok: t('ns.yes'), cancel: t('ns.no'),
      link: { label: t('ns.link'), url: `${location.origin}/privacy?lang=${i18n.lang}` } });
    if (yes === null) return;
    try { await setNameShare(yes); } catch { /* the chat opens anyway; the switch answers later */ }
  }
  openLink(CREATOR);
}
