// The Google Play app's banner (screens/afisha/PlayBanner) for Android phones in Telegram: a small card on the Afisha,
// only after the person did something useful this launch (USEFUL, heard by lib/stats.ts `count`), never at the entry.
// One tap ends it on this phone for good: its cross, or the tap that goes to Google Play. A phone that saw the old
// entry sheet (the same mark) never gets it; never once the person has opened the installed app (/api/me's
// androidApp), never in that app itself (it isn't Telegram). iPhones keep the home-screen offer (InstallSheet).
// Storage blocked: never shown (a close could not be kept). No imports: the rule is tested on its own (play.test.ts).

export const PLAY_URL = 'https://play.google.com/store/apps/details?id=kz.sow.kbtu';
const KEY = 'play.shown';

/** what counts as having done something: signed up, followed, applied, reacted, wrote, added a friend or a date */
export const USEFUL: ReadonlySet<string> = new Set(['do.signup', 'do.follow', 'do.casting', 'join.sent', 'do.heart', 'do.comment', 'do.forum',
  'do.coming', 'do.friend', 'do.anon', 'do.calendar']);

export type Who = { telegram: boolean; android: boolean; hasApp: boolean; acted: boolean };

/** Whether this person on this phone gets the banner now: `acted` this launch, and no mark here (the old sheet's or a close). */
export function playBanner(who: Who, store: Pick<Storage, 'getItem'>): boolean {
  if (!who.telegram || !who.android || who.hasApp || !who.acted) return false;
  try { return store.getItem(KEY) === null; } catch { return false; }
}

/** Closed (or taken to Google Play): never again on this phone. */
export function playClosed(store: Pick<Storage, 'setItem'>, now = Date.now()): void {
  try { store.setItem(KEY, String(now)); } catch { /* blocked: gone for this launch only */ }
}
