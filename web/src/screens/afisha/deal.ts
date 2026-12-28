// The Clubs tab's hand of three: which clubs are dealt to me, in what order, and the one reason each gives.
import type { EventCard, Org, OrgCategory } from '../../lib/api';

/** Why a club is in my hand: the strongest thing it has for me. */
export type Why = 'friends' | 'going' | 'like' | 'cast' | 'due' | 'open' | 'event' | 'loved';
export interface Dealt { o: Org; why: Why }
export const HAND = 3;
const DAY = 86400;

/** A club I could still join: a student club that is not mine in any way yet. */
export const free = (o: Org): boolean =>
  o.kind === 'club' && !o.myRole && !o.subscribed && o.myRequest !== 'pending' && !o.round?.applied;

/** Every club I could join, the best for me first, each with its reason. `likes`: the interests I lit; `no`: the ones
 *  I passed on; `events`: the Afisha's, for the clubs whose event I am going to; `casts`: clubs with a casting on now. */
export function rank(orgs: Org[], likes: ReadonlySet<OrgCategory>, no: ReadonlySet<number>, events: EventCard[], now: number, casts: ReadonlySet<number> = new Set()): Dealt[] {
  const going = new Set(events.filter((e) => e.my && e.startsAt > now && e.status === 'published').map((e) => e.org.id));
  return orgs.filter((o) => free(o) && !no.has(o.id)).map((o) => {
    const due = o.round ? o.round.closesAt - now : Infinity;
    const points: [Why, number][] = [
      ['friends', o.friendsN ? 30 + 5 * Math.min(o.friendsN, 3) : 0],
      ['like', o.category && likes.has(o.category) ? 40 : 0],
      ['going', going.has(o.id) ? 32 : 0],
      ['cast', casts.has(o.id) ? 30 : 0],
      ['due', due > 0 && due < 3 * DAY ? 28 : 0],
      ['open', o.round || (o.recruiting && o.myRequest !== 'rejected') ? 20 : 0],
      ['event', o.upcoming ? 10 : 0],
    ];
    const best = points.reduce((a, b) => (b[1] > a[1] ? b : a));
    const sum = points.reduce((n, p) => n + p[1], 0) - (o.quiet ? 15 : 0) + Math.min(o.rank, 900) / 1000; // Popular's order breaks a tie
    return { o, why: best[1] ? best[0] : 'loved' as Why, sum };
  }).sort((a, b) => b.sum - a.sum || a.o.id - b.o.id).map(({ o, why }) => ({ o, why }));
}

/** The hand on turn `turn`: three at a time, around again once everyone was shown. */
export function hand(all: Dealt[], turn: number): Dealt[] {
  if (all.length <= HAND) return all;
  const at = (turn * HAND) % all.length;
  return [...all.slice(at), ...all.slice(0, at)].slice(0, HAND);
}
