// What a guest wanted when the sign-in came up (session.svelte.ts asStudent `again`): a start param, or one the phone alone
// keeps (go_, save_, sub_, apply_ and an id), never a link: a shared link must not sign anyone up for anything. Nor do rc_
// and iv_ travel: a round with no questions is sent by opening them (openers.ts quickApply).
import type { Key } from '../i18n/index.svelte';

/** The same thing as a link anyone may open: the event or the club itself, one tap away. */
export const asLink = (p: string): string => p.replace(/^(?:go|save)_/, 'ev_').replace(/^(?:sub|apply|rc|iv)_/, 'cl_');

/** The bot's start param for "confirm me", with what comes after it: outside Telegram the sign-in goes on over there. */
export function verifyLink(p: string | null): string {
  const to = p ? asLink(p) : '';
  return /^[\w-]{1,57}$/.test(to) ? `verify_${to}` : 'verify'; // Telegram takes 64 letters, digits, _ and - at most
}

const WHY: Record<string, Key> = { go: 'login.whyGo', ev: 'login.whyEvent', save: 'login.whySave', r: 'login.whyFriend', u: 'login.whyPerson', sub: 'login.whyFollow',
  cl: 'login.whyOpenClub', apply: 'login.whyClub', join: 'login.whyClub', rc: 'login.whyClub', iv: 'login.whyClub', ci: 'login.whyCheckin', fp: 'login.whyForum' };
/** The sign-in sheet's heading: what the person just tapped. */
export function whyOf(p: string | null): Key {
  const kind = p?.match(/^[a-z]+/)?.[0] ?? '';
  return Object.prototype.hasOwnProperty.call(WHY, kind) ? WHY[kind] : 'login.big'; // a link may say verify_constructor
}
