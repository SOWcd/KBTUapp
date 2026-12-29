// The Feed's order (screens/afisha/Feed.svelte): events, soonest first, and between them the clubs' own videos and
// pictures from News. Events lead: a post stands after every GAP of them, a video and a picture in turn; what found no
// place between them follows the last event, so old videos fill a quiet week and bury nothing.
import type { EventCard, Post } from './api';
import { clip } from './embed';

const GAP = 3, MAX = 20, FRESH = 30 * 86400; // posts in one Feed; a picture older than this is no news (a video may be)

export type Slide = { key: string; e: EventCard; p?: undefined } | { key: string; p: Post; e?: undefined };
/** The posts' places, fixed for one opening: a refresh under the reader then moves no slide (a moved player starts over). */
export type Places = { order: Map<number, number>; posts: { id: number; after: number }[] };

/** What a slide can show: a video that plays here or a fresh picture. A Telegram post whose video or file only its own
 *  widget opens, and a casting (it has its own strip), stay in News. */
const picture = (p: Post, now: number) => !!p.photo && !p.casting && !p.tg?.media && p.createdAt > now - FRESH;

/** Both lists come in the server's order (events by time, posts by News' rank). `from`: events already scrolled past,
 *  when the posts landed only after the Feed was open. */
export function feedPlaces(events: EventCard[], posts: Post[], now: number, from = 0): Places {
  const videos = posts.filter((p) => clip(p)), pictures = posts.filter((p) => !clip(p) && picture(p, now));
  const turn = Array.from({ length: Math.max(videos.length, pictures.length) }, (_, i) => [videos[i], pictures[i]]).flat().filter(Boolean);
  return {
    order: new Map(events.map((e, i) => [e.id, i])),
    posts: turn.slice(0, MAX).map((p, i) => ({ id: p.id, after: Math.max(GAP, from) + GAP * i })),
  };
}

/** The slides now: the live events with the posts at their places; a post hidden or taken down since is gone. */
export function feedSlides(events: EventCard[], posts: Post[], places: Places | null): Slide[] {
  const live = new Map(posts.map((p) => [p.id, p])), wait = [...(places?.posts ?? [])], out: Slide[] = [];
  const put = (upTo: number) => {
    while (wait.length && wait[0].after <= upTo) { const p = live.get(wait.shift()!.id); if (p) out.push({ key: `p${p.id}`, p }); }
  };
  for (const e of events) { put(places?.order.get(e.id) ?? -1); out.push({ key: `e${e.id}`, e }); }
  put(Infinity);
  return out;
}
