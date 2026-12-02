// The Forum tab's own actions on channel.svelte.ts's feeds: delete with undo, the heart, "I'm coming", "Show earlier". Only
// the lazy Channel screen runs them, so they stay out of the start's JS.
import { api, ApiErr, type ChannelFeedPost, type ChannelHeart, type ChannelOrder } from '../api';
import { channel, orders, pages, stamp, touched, loadChannel, updateChannelPosts } from './channel.svelte';

export function removeChannelPost(id: number) {
  const removed: { order: ChannelOrder; post: ChannelFeedPost; index: number }[] = [];
  for (const order of orders) {
    const page = pages[order], index = page.posts?.findIndex((p) => p.id === id) ?? -1;
    if (page.posts && index >= 0) {
      removed.push({ order, post: page.posts[index], index });
      page.posts = page.posts.filter((p) => p.id !== id);
    }
  }
  touched();
  return () => {
    touched();
    for (const { order, post, index } of removed) {
      const posts = pages[order].posts;
      if (posts && !posts.some((p) => p.id === id)) posts.splice(index, 0, post);
    }
  };
}

// A poll can replace a card while a tap is in flight. Keep the optimistic count over the feed
// until the server confirms the last tap, sending at most one request per post at a time.
export const pendingHearts = $state<Record<number, ChannelHeart>>({});

export async function toggleHeart(post: ChannelFeedPost): Promise<void> {
  const id = post.id, pending = pendingHearts[id], current = pending ?? post;
  pendingHearts[id] = { hearted: !current.hearted, hearts: current.hearts + (current.hearted ? -1 : 1) };
  if (pending) return;
  try {
    for (;;) {
      const result = await api.setChannelHeart(id, pendingHearts[id].hearted);
      touched();
      for (const order of orders) {
        const row = pages[order].posts?.find((p) => p.id === id);
        if (row) Object.assign(row, result);
      }
      Object.assign(post, result);
      if (result.hearted === pendingHearts[id].hearted) break;
      pendingHearts[id].hearts = result.hearts + (result.hearted ? -1 : 1);
    }
  } finally {
    delete pendingHearts[id];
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
export async function loadOlder(): Promise<number[]> {
  const order = channel.order, page = pages[order], cursor = page.cursor;
  if (!cursor) return [];
  const at = stamp(), request = ++page.request, wasPaging = page.paging;
  page.paging = true;
  try {
    const got = await api.channelFeed(order, cursor);
    if (request !== page.request) return [];
    if (at !== stamp()) { page.paging = wasPaging; return []; }
    const have = new Set((page.posts ?? []).map((p) => p.id)), add = got.posts.filter((p) => !have.has(p.id));
    page.posts = [...(page.posts ?? []), ...add];
    page.cursor = got.cursor;
    return add.map((p) => p.id);
  } catch (e) {
    if (request !== page.request) return [];
    if (e instanceof ApiErr && e.code === 'not_found' && e.message === 'feed_cursor') {
      page.paging = false;
      await loadChannel(order);
      return [];
    }
    page.paging = wasPaging;
    throw e;
  }
}
