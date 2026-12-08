// The Forum tab's feed (its taps and paging, which the start never runs, are in channelActions.svelte.ts) (screens/forum/Channel): the channel's posts and my own, asked for with the app (the speed rule:
// a page never waits for its data when it opens), refreshed quietly when the tab comes into view. In memory only:
// the posts' words stay out of the launch copy. focus: a post to bring into view (the bot's startapp=fp_<id> button).
// more: an older page may be there ("Show earlier", loadOlder).
import { api, type ChannelFeedPost, type ChannelOrder, type ChannelVisit, type ForumWhy } from '../api';

export const orders: ChannelOrder[] = ['for_you', 'new', 'advice'];
const empty = () => ({ posts: null as ChannelFeedPost[] | null, cursor: null as string | null, paging: false, request: 0 });
export const pages = $state({ for_you: empty(), new: empty(), advice: empty() });
export const channel = $state({
  writing: 0, visit: null as ChannelVisit | null, order: 'for_you' as ChannelOrder,
  focus: null as number | null, why: {} as Record<number, ForumWhy>,
  get feed() { return pages[this.order].posts; },
  set feed(posts: ChannelFeedPost[] | null) { pages[this.order].posts = posts; },
  get more() { return !!pages[this.order].cursor; },
});

export function selectChannelOrder(order: ChannelOrder) {
  channel.order = order;
  void loadChannel(order);
}

export function refreshChannel(order = channel.order) {
  pages[order].paging = false;
  return loadChannel(order);
}

export function updateChannelPosts(update: (posts: ChannelFeedPost[]) => ChannelFeedPost[]) {
  for (const order of orders) {
    const page = pages[order];
    if (page.posts || order === channel.order) page.posts = update(page.posts ?? []);
  }
}

/** Every live post both feeds hold, once (the global search reads them before asking the server). */
export function channelPosts(): ChannelFeedPost[] {
  const all = new Map<number, ChannelFeedPost>();
  for (const order of orders) for (const p of pages[order].posts ?? []) if (p.status === 'live') all.set(p.id, p);
  return [...all.values()];
}

export function warmChannelFeeds() {
  for (const order of orders) void loadChannel(order);
}

// bumped by a change of mine (a post, a delete): a refresh asked before it lands stale (the 30 s poll answering after my
// delete brought the post back, after my post's answer took it away), so it's dropped; the next one is fresh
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

// Refresh the dot even while another tab is open. An older GET must keep a visit confirmed meanwhile.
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
  const timer = setInterval(poll, 30_000);
  document.addEventListener('visibilitychange', poll);
  return () => {
    active = false;
    clearInterval(timer);
    document.removeEventListener('visibilitychange', poll);
    channel.visit = null;
    pendingVisit = null;
  };
}

export async function loadChannel(order = channel.order): Promise<void> {
  const page = pages[order];
  // Once paging starts, keep the original order and cursor while the student reads.
  if (page.paging) return;
  const at = gen, request = ++page.request;
  try {
    const got = await api.channelFeed(order);
    if (at !== gen || request !== page.request) return;
    const next = [...(page.posts ?? []).filter((p) => p.id < 0), ...got.posts];
    if (!page.posts || JSON.stringify(next) !== JSON.stringify($state.snapshot(page.posts))) page.posts = next;
    page.cursor = got.cursor;
  } catch {
    if (at === gen && request === page.request && !page.posts) page.posts = [];
  }
}
