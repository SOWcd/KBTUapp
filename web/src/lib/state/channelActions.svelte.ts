// The Forum tab's own actions on channel.svelte.ts's feeds: delete with undo, reactions, polls, "I'm coming", "Show earlier". Only
// the lazy Channel screen runs them, so they stay out of the start's JS.
import { api, ApiErr, type ChannelFeedPost, type ChannelReactions, type ChannelPoll } from '../api';
import { channel, feedKeys, keepNews, pages, place, reading, stamp, touched, loadChannel, updateChannelPosts, type FeedKey } from './channel.svelte';

export function refreshChannel(key: FeedKey = channel.key) {
  const page = pages[key];
  if (page) page.paging = false;
  return loadChannel(key);
}

export function removeChannelPost(id: number) {
  const removed: { key: FeedKey; post: ChannelFeedPost; index: number }[] = [];
  for (const key of feedKeys()) {
    const page = pages[key]!, index = page.posts?.findIndex((p) => p.id === id) ?? -1;
    if (page.posts && index >= 0) {
      removed.push({ key, post: page.posts[index], index });
      page.posts = page.posts.filter((p) => p.id !== id);
    }
  }
  touched();
  return () => {
    touched();
    for (const { key, post, index } of removed) {
      const posts = pages[key]?.posts;
      if (posts && !posts.some((p) => p.id === id)) posts.splice(index, 0, post);
    }
  };
}

/** My posts that never reached the server, by their stand-in's id: how to send each again. */
export const unsent = $state<Record<number, () => void>>({});
export function discardUnsent(id: number): void {
  delete unsent[id];
  updateChannelPosts((posts) => posts.filter((p) => p.id !== id));
}

/** Changed cards from the server (wire.ts) into every feed held: in place, a new one where it stands in the channel. */
export function applyLive(cards: ChannelFeedPost[], gone: number[]): void {
  keepNews(() => putLive(cards, gone));
  putLive(cards, gone);
}
function putLive(cards: ChannelFeedPost[], gone: number[]): void {
  // sent after all, its answer lost on the way: the real card takes over from the one marked "not sent"
  for (const p of pages.new.posts ?? []) if (unsent[p.id] && cards.some((c) => c.mine && c.body === p.body && c.anon === p.anon
    && c.photos.length === p.photos.length && p.photos.every((photo, i) => photo.id != null && photo.id === c.photos[i].id))) discardUnsent(p.id);
  for (const key of feedKeys()) {
    const page = pages[key]!;
    if (!page.posts) continue;
    const have = new Set(page.posts.map((p) => p.id));
    // under the last page read: it comes with "Show earlier"
    const end = page.cursor ? Math.min(...page.posts.map((p) => p.msg ?? Infinity)) : 0;
    const mine = cards.filter((c) => have.has(c.id) || (key === 'mc' ? c.topic === 'mc' : c.topic !== 'mc' && (key === channel.order || c.tag === key)) && (c.msg ?? Infinity) > end);
    if (mine.length || gone.some((id) => have.has(id))) page.posts = place(page.posts, mine, gone);
  }
}

// A refresh can replace a card while a tap is in flight. Pending choices cover every copy until confirmed.
// the five are ones Telegram's own reactions have too, so the channel's message and the app's row read as one set
export const REACTIONS = ['❤️', '👍', '🤣', '😢', '🔥'] as const;
export const pendingReactions = $state<Record<number, ChannelReactions>>({});
export const pendingVotes = $state<Record<number, ChannelPoll>>({});

function put(post: ChannelFeedPost, change: Partial<ChannelFeedPost>) {
  touched();
  Object.assign(post, change);
  for (const key of feedKeys()) {
    const row = pages[key]?.posts?.find((p) => p.id === post.id);
    if (row) Object.assign(row, change);
  }
}

function reactionAt(current: ChannelReactions, pick: string | null): ChannelReactions {
  const counts = new Map(current.picks.map((r) => [r.emoji, r.n]));
  if (current.pick) counts.set(current.pick, Math.max(0, (counts.get(current.pick) ?? 0) - 1));
  if (pick) counts.set(pick, (counts.get(pick) ?? 0) + 1);
  const picks = [...counts].filter(([, n]) => n > 0).map(([emoji, n]) => ({ emoji, n }));
  picks.sort((a, b) => REACTIONS.findIndex((e) => e === a.emoji) - REACTIONS.findIndex((e) => e === b.emoji));
  return { picks, pick, hearts: Math.max(0, current.hearts + Number(!!pick) - Number(!!current.pick)), hearted: !!pick };
}

/** One request per post at a time; tapping the current emoji removes it, another replaces it. The last tap is what
 *  counts: a request that failed under a newer one is that one's to make good. */
export async function toggleReaction(post: ChannelFeedPost, emoji: string): Promise<void> {
  const id = post.id, pending = pendingReactions[id];
  const current = pending ?? { ...post, picks: post.picks ?? [], pick: post.pick ?? null };
  pendingReactions[id] = reactionAt(current, current.pick === emoji ? null : emoji);
  if (pending) return;
  try {
    for (;;) {
      const sent = pendingReactions[id].pick;
      let result: ChannelReactions;
      try { result = await api.setChannelReaction(id, sent); }
      catch (e) { if (pendingReactions[id].pick === sent) throw e; continue; }
      put(post, result);
      const wanted = pendingReactions[id].pick;
      if (result.pick === wanted) break;
      pendingReactions[id] = reactionAt(result, wanted);
    }
  } finally {
    delete pendingReactions[id];
  }
}

/** Final votes acknowledge the tap immediately, but only the server may reveal option counts. No choice is stored. */
export async function votePoll(post: ChannelFeedPost, choice: number): Promise<void> {
  const poll = post.poll, id = post.id;
  if (!poll || pendingVotes[id] || poll.voted || poll.closed || poll.closes == null || poll.closes <= Date.now() / 1000
    || post.status !== 'live' || !post.msg || choice < 0 || choice >= poll.options.length) return;
  pendingVotes[id] = { ...poll, voted: true, counts: null };
  try {
    put(post, { poll: await api.voteChannelPoll(id, choice) });
  } catch (e) {
    // Another device may have voted, or the poll closed while it was on screen.
    if (e instanceof ApiErr && e.code === 'conflict') {
      try { put(post, { poll: (await api.channelPost(id)).poll }); } catch { /* next refresh retries */ }
    }
    throw e;
  } finally {
    delete pendingVotes[id];
  }
}

/** "I'm coming" to an ask for help, flipped on every copy of the card in the same frame; the server's count after,
 *  the old state back if it refuses */
const pendingComing: Record<number, boolean | undefined> = {}; // latest choice; one write per post at a time
export async function toggleComing(post: ChannelFeedPost): Promise<void> {
  const id = post.id, was = post.help;
  if (!was) return;
  const pending = pendingComing[id];
  // the card in hand too (a shared post opened outside the loaded pages is only that)
  const set = (help: ChannelFeedPost['help']) => { post.help = help; updateChannelPosts((posts) => posts.map((p) => (p.id === id ? { ...p, help } : p))); };
  const me = pendingComing[id] = !(pending ?? was.me);
  set({ ...was, me, coming: Math.max(0, was.coming + Number(me) - Number(was.me)) });
  if (pending !== undefined) return;
  let confirmed = was;
  try {
    for (;;) {
      const got = await api.setChannelComing(id, pendingComing[id]!);
      touched();
      confirmed = { ...confirmed, ...got };
      const me = pendingComing[id]!;
      set({ ...confirmed, me, coming: Math.max(0, got.coming + Number(me) - Number(got.me)) });
      if (got.me === me) break;
    }
  } catch (e) {
    set(confirmed);
    throw e;
  } finally {
    delete pendingComing[id];
  }
}

/** Continue the current snapshot. Restart from the top when it expires. */
export const loadOlder = (key: FeedKey = channel.key): Promise<number[]> => reading((landed) => older(key, landed));
async function older(key: FeedKey, landed: () => void): Promise<number[]> {
  const page = pages[key], cursor = page?.cursor;
  if (!page || !cursor) return [];
  const at = stamp(), request = ++page.request, wasPaging = page.paging;
  page.paging = true;
  try {
    const got = await api.channelFeed(channel.order, cursor, key === channel.order ? undefined : key);
    if (request !== page.request) return [];
    if (at !== stamp()) { page.paging = wasPaging; return []; }
    const posts = page.posts ?? [], tail = new Set(page.tail), ids = new Set(got.posts.map((p) => p.id));
    const prefix = posts.filter((p) => !tail.has(p.id)), have = new Set(prefix.map((p) => p.id));
    const add = got.posts.filter((p) => !have.has(p.id));
    const rest = got.cursor ? posts.filter((p) => tail.has(p.id) && !ids.has(p.id)) : [];
    page.posts = [...prefix, ...add, ...rest];
    page.tail = rest.map((p) => p.id);
    page.cursor = got.cursor;
    landed();
    return add.map((p) => p.id);
  } catch (e) {
    if (request !== page.request) return [];
    if (e instanceof ApiErr && e.code === 'not_found' && e.message === 'feed_cursor') {
      page.paging = false;
      await loadChannel(key);
      return [];
    }
    page.paging = wasPaging;
    throw e;
  }
}
