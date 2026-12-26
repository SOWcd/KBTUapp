// The Forum tab's feed (its taps and paging, which the start never runs, are in channelActions.svelte.ts) (screens/forum/Feed): the channel's posts and my own, asked for with the app (the speed rule:
// a page never waits for its data when it opens), refreshed quietly when the tab comes into view and kept live by wire.ts. In memory only:
// the posts' words stay out of the launch copy. focus: a post to bring into view (the bot's startapp=fp_<id> button).
// more: an older page may be there ("Show earlier", loadOlder). tag: the topic filter (null: all); a topic's own pages
// come on its first pick, and until they do its posts among the loaded ones stand in (the tap answers in the frame).
import { api, type ChannelFeedPost, type ChannelOrder, type ChannelVisit, type ForumTag, type ForumWhy } from '../api';

/** the feed whole ('new', the newest first), one topic's, or the Minecraft server's builds ('mc', a post's `topic`:
 *  their own place, screens/forum/Smp; the whole feed and the topics leave them out, as the server does) */
export type FeedKey = ChannelOrder | ForumTag | 'mc';
const empty = () => ({ posts: null as ChannelFeedPost[] | null, cursor: null as string | null, paging: false, request: 0, failed: false });
export const pages = $state<{ new: ReturnType<typeof empty> } & Partial<Record<ForumTag | 'mc', ReturnType<typeof empty>>>>({ new: empty() });
/** the feeds held: the whole one, and each topic's picked so far */
export const feedKeys = () => Object.keys(pages) as FeedKey[];
// read back through the state: the assignment's own value is the plain object, which no screen watches
const pageOf = (key: FeedKey) => { pages[key] ??= empty(); return pages[key]!; };
export const channel = $state({
  visit: null as ChannelVisit | null, order: 'new' as ChannelOrder, tag: null as ForumTag | null,
  focus: null as number | null, why: {} as Record<number, ForumWhy>,
  get key(): FeedKey { return this.tag ?? this.order; },
  get feed() {
    const tag = this.tag;
    return (tag && pages[tag]?.posts) ?? (tag ? pages[this.order].posts?.filter((p) => p.tag === tag || p.id < 0) ?? null : pages[this.order].posts);
  },
  set feed(posts: ChannelFeedPost[] | null) { pageOf(this.key).posts = posts; },
  get more() { return !!pages[this.key]?.cursor; },
});

export function refreshChannel(key = channel.key) {
  pageOf(key).paging = false;
  return loadChannel(key);
}

export function updateChannelPosts(update: (posts: ChannelFeedPost[]) => ChannelFeedPost[]) {
  for (const key of feedKeys()) {
    const p = pageOf(key);
    if (p.posts || key === channel.order) p.posts = update(p.posts ?? []);
  }
}

/** Every live post the feeds hold, once (the global search reads them before asking the server). */
export function channelPosts(): ChannelFeedPost[] {
  const all = new Map<number, ChannelFeedPost>();
  for (const key of feedKeys()) for (const p of pages[key]?.posts ?? []) if (p.status === 'live') all.set(p.id, p);
  return [...all.values()];
}

export function warmChannelFeeds() {
  void loadChannel(channel.order);  // the topics' pages: on their first pick
}

// bumped by a change of mine (a post, a delete): a refresh asked before it lands stale (one answering after my delete
// brought the post back, after my post's answer took it away), so it's dropped and asked again
let gen = 0;
export const touched = () => { gen++; };
export const stamp = () => gen;

let pendingVisit = $state.raw<{ msg: number } | null>(null);
export const channelUnread = () => !!channel.visit && channel.visit.latest > Math.max(channel.visit.seen, pendingVisit?.msg ?? 0);

export async function markChannelSeen(msg: number): Promise<void> {
  if (!channel.visit || msg <= Math.max(channel.visit.seen, pendingVisit?.msg ?? 0)) return;
  const visit = { msg };
  pendingVisit = visit;
  try {
    await api.markChannelSeen(msg);
    if (pendingVisit === visit && channel.visit) channel.visit.seen = Math.max(channel.visit.seen, msg);
  } catch { /* retry when the next poll comes in */ }
  finally { if (pendingVisit === visit) pendingVisit = null; }
}

/** These cards in the list by the channel's order (the newest first; mine not out yet on top), over their older copies. */
export function place(posts: ChannelFeedPost[], cards: ChannelFeedPost[], gone: Iterable<number> = []): ChannelFeedPost[] {
  const old = new Map(posts.map((p) => [p.id, p])), off = new Set([...gone, ...cards.map((p) => p.id)]);
  const next = posts.filter((p) => !off.has(p.id)), at = (p: ChannelFeedPost) => p.msg ?? Infinity;
  for (const card of cards) {
    const was = old.get(card.id), i = next.findIndex((p) => at(p) < at(card));
    next.splice(i < 0 ? next.length : i, 0, was && JSON.stringify(was) === JSON.stringify(card) ? was : card); // unchanged: the same row, no redraw
  }
  return next;
}

// The dot: asked at the start and on coming back; between, wire.ts moves `latest`. An older GET must keep a visit confirmed meanwhile.
export function watchChannelVisit(): () => void {
  let active = true, loading = false;
  const poll = async () => {
    if (loading || document.hidden) return;
    loading = true;
    try {
      const visit = await api.channelVisit();
      if (active) channel.visit = { latest: visit.latest, seen: Math.max(visit.seen, channel.visit?.seen ?? 0) };
    } catch { /* retry on the next poll */ } finally { loading = false; }
  };
  void poll();
  document.addEventListener('visibilitychange', poll);
  return () => {
    active = false;
    document.removeEventListener('visibilitychange', poll);
    channel.visit = null;
    pendingVisit = null;
  };
}

// what wire.ts brought while a page was on its way: put over that page when it lands (it may be from before the news)
let reads = 0;
const heard: (() => void)[] = [];
/** A page's read; its answer goes through `landed` first thing after it is set. */
export async function reading<T>(run: (landed: () => void) => Promise<T>): Promise<T> {
  const from = heard.length;
  reads++;
  try { return await run(() => { for (const again of heard.slice(from)) again(); }); }
  finally { if (!--reads) heard.length = 0; }
}
export const keepNews = (again: () => void) => { if (reads) heard.push(again); };

/** false: it failed, what is shown stays. */
export const loadChannel = (key: FeedKey = channel.key): Promise<boolean> => reading((landed) => load(key, landed));
async function load(key: FeedKey, landed: () => void): Promise<boolean> {
  const page = pageOf(key);
  const at = gen, request = ++page.request;
  page.failed = false;
  try {
    const got = await api.channelFeed(channel.order, undefined, key === channel.order ? undefined : key);
    if (request !== page.request) return true;
    if (at !== gen) return loadChannel(key);
    if (page.paging && page.posts) {
      // older pages are open: the fresh first page goes over the list's top, the pages under it and their cursor stay
      const have = new Set(page.posts.map((p) => p.id)), ids = new Set(got.posts.map((p) => p.id));
      const end = got.cursor ? Math.min(...got.posts.map((p) => p.msg ?? Infinity)) : 0;
      if (!got.cursor || got.posts.some((p) => p.msg && have.has(p.id))) {
        page.posts = place(page.posts, got.posts, page.posts.filter((p) => p.id > 0 && (p.msg ?? Infinity) >= end && !ids.has(p.id)).map((p) => p.id));
        landed();
        return true;
      }
      page.paging = false; // more than a page of new posts since: a hole between them and the old ones, so the list starts over
    }
    const next = [...(page.posts ?? []).filter((p) => p.id < 0), ...got.posts];
    if (!page.posts || JSON.stringify(next) !== JSON.stringify($state.snapshot(page.posts))) page.posts = next;
    page.cursor = got.cursor;
    landed();
    return true;
  } catch {
    if (at === gen && request === page.request) page.failed = true;
    return false;
  }
}
