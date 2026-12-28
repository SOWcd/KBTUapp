// The home-screen app's push offer, one of the launch's moments (moments.ts). A module of its own: only the entrance
// outside Telegram asks for it, and web push stays out of the start.
import { t } from '../i18n/index.svelte';
import { offerWebPush, pushOfferable } from '../webpush.svelte';
import { session } from './session.svelte';
import { moment } from './ui.svelte';

const PUSH_OFFERED = 'kb-push-offered';
// once per sign-in: "Not now" holds until the session ends, and the next sign-in (push off by then) is asked again
if (typeof window !== 'undefined') for (const end of ['kb:signedOut', 'kb:web-session-ended']) addEventListener(end, () => { try { localStorage.removeItem(PUSH_OFFERED); } catch { /* blocked */ } });
export function webPushHint() {
  moment(() => {
    if (!session.me || session.me.demo || session.revoked || session.banned || !pushOfferable()) return;
    try { if (localStorage.getItem(PUSH_OFFERED)) return; } catch { return; }
    return offerWebPush(t('set.pushOffer'), () => {
      try { localStorage.setItem(PUSH_OFFERED, '1'); } catch { /* this launch still waits for the answer */ }
    });
  }, true); // past the launch's budget: a home-screen app's first launch is the one moment it can be asked in time
}
