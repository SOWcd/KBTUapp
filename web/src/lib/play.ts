// The Google Play app's invite (PlaySheet) for Android phones in Telegram: on entry, once; closed either way (installed
// from it or "Not now"), not again for three weeks; never once the person has opened the installed app (/api/me's
// androidApp), never in that app itself (it isn't Telegram), never on a launch that came for something (a deep link).
// iPhones keep the home-screen offer (InstallSheet). Kept on this phone; storage blocked: never shown, never a nag.
// No imports: the rule is tested on its own (play.test.ts).

export const PLAY_URL = 'https://play.google.com/store/apps/details?id=kz.sow.kbtu';
export const AGAIN_AFTER = 21 * 86400_000;
const KEY = 'play.shown';

export type Who = { telegram: boolean; android: boolean; deepLink: boolean; hasApp: boolean };

/** Whether this person on this phone sees the invite now, `last` its last showing here (ms; null: never). */
export function playDue(who: Who, last: number | null, now: number): boolean {
  if (!who.telegram || !who.android || who.deepLink || who.hasApp) return false;
  return last === null || !(now - last < AGAIN_AFTER); // a broken mark counts as never
}

/** playDue against this phone's mark, marking it shown when due (asked as it shows: one the launch's budget dropped
 *  comes next launch). */
export function playInvite(who: Who, store: Pick<Storage, 'getItem' | 'setItem'>, now = Date.now()): boolean {
  try {
    const v = store.getItem(KEY);
    if (!playDue(who, v === null ? null : Number(v), now)) return false;
    store.setItem(KEY, String(now));
    return true;
  } catch { return false; }
}
