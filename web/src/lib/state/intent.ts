// What a guest wanted when the sign-in came up (session.svelte.ts asStudent `again`): a start param, or one of three the
// phone alone keeps (go_, save_, sub_ and an id), never a link: a shared link must not sign anyone up for anything.
import type { Key } from '../i18n/index.svelte';

/** The same thing as a link anyone may open: the event or the club itself, one tap away. */
export const asLink = (p: string): string => p.replace(/^(?:go|save)_/, 'ev_').replace(/^sub_/, 'cl_');

/** The bot's start param for "confirm me", with what comes after it: outside Telegram the sign-in goes on over there. */
export function verifyLink(p: string | null): string {
  const to = p ? asLink(p) : '';
  return /^[\w-]{1,57}$/.test(to) ? `verify_${to}` : 'verify'; // Telegram takes 64 letters, digits, _ and - at most
}

const WHY: Record<string, Key> = { go: 'login.whyGo', ev: 'login.whyGo', save: 'login.whySave', r: 'login.whyFriend', u: 'login.whyPerson', sub: 'login.whyFollow',
  cl: 'login.whyClub', join: 'login.whyClub', rc: 'login.whyClub', iv: 'login.whyClub', ci: 'login.whyCheckin', fp: 'login.whyForum' };
/** The sign-in sheet's heading: what the person just tapped. */
export const whyOf = (p: string | null): Key => WHY[p?.match(/^[a-z]+/)?.[0] ?? ''] ?? 'login.big';
