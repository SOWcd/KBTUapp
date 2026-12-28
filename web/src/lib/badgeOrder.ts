// My clubs' badges on the Clubs tab, in order: the one I'm president of first (of several, the one opened last), then
// the others by role, again the last opened first. Following a club gives no badge: only memberships come in here.
import type { Membership } from './api';
import { byRank } from './perms';

// shortcut: which club was opened last is kept on this phone alone; on the server once people ask for it on two devices
const KEY = 'kbtu.clubs.used';
export function used(): number[] {
  try { const v: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]'); return Array.isArray(v) ? v : []; } catch { return []; }
}
/** This club was opened just now (its Studio). */
export function noteUsed(org: number): void {
  try { localStorage.setItem(KEY, JSON.stringify([org, ...used().filter((x) => x !== org)].slice(0, 20))); } catch { /* blocked: the order by role alone */ }
}
export function badgeOrder(mine: Membership[], last: number[]): Membership[] {
  const at = (m: Membership) => { const i = last.indexOf(m.org.id); return i < 0 ? last.length : i; };
  return [...mine].sort((a, b) => byRank(a, b) || at(a) - at(b));
}
