// The live line (wire.ts): what it asks and when, and what it does with the answers.
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({ loadEvents: vi.fn(async () => {}), loadPublicPosts: vi.fn(async () => {}), loadNews: vi.fn(async () => {}), loadCastings: vi.fn(async () => true),
  channelFeed: vi.fn(), activated: () => {}, deactivated: () => {} }));
vi.mock('../api', async () => ({ ApiErr: (await import('../api/errors')).ApiErr, api: { channelFeed: h.channelFeed } }));
vi.mock('../api/client', () => ({ authHeaders: () => ({ Authorization: 'tma x' }) }));
vi.mock('../tg', () => ({ on: (e: 'activated' | 'deactivated', f: () => void) => { h[e] = f; return () => {}; } }));
vi.mock('./data.svelte', () => ({ loadEvents: h.loadEvents, loadPublicPosts: h.loadPublicPosts, loadNews: h.loadNews, loadCastings: h.loadCastings }));
vi.mock('./recovery', () => ({ accountClosed: () => false, accountRequest: () => new AbortController().signal }));
import { channel, pages } from './channel.svelte';
import { hear, wire } from './wire';
import type { ChannelFeedPost } from '../api';

const post = (id: number, more: Partial<ChannelFeedPost> = {}): ChannelFeedPost => ({ id, body: 'x', status: 'live', at: 0, msg: id, anon: false, nick: null, sign: 'A', mine: false, person: null, comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, hot: false, photos: [], ...more });

type Ask = { url: string; signal: AbortSignal; answer: (news: unknown) => void; fail: (status?: number) => void };
let asks: Ask[], doc: EventTarget & { hidden: boolean; scrolled: number; querySelector: () => { scrollTop: number } }, stop: () => void;
const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(async () => {
  vi.useFakeTimers();
  asks = [];
  doc = Object.assign(new EventTarget(), { hidden: false, scrolled: 0, querySelector: () => ({ scrollTop: doc.scrolled }) });
  vi.stubGlobal('document', doc);
  const win = new EventTarget();
  vi.stubGlobal('addEventListener', win.addEventListener.bind(win));
  vi.stubGlobal('removeEventListener', win.removeEventListener.bind(win));
  vi.stubGlobal('fetch', (url: string, { signal }: { signal: AbortSignal }) => new Promise((done, no) => {
    signal.addEventListener('abort', () => no(new Error('aborted')));
    asks.push({ url, signal, answer: (news) => done({ ok: true, json: async () => news }), fail: (status) => (status ? done({ ok: false, status }) : no(new Error('network'))) });
  }));
  vi.clearAllMocks();
  pages.new.posts = [post(3), post(1)]; pages.new.cursor = null; pages.new.paging = false;
  channel.visit = { latest: 3, seen: 3 };
  stop = wire();
  await settle();
  h.channelFeed.mockResolvedValue({ posts: [post(3), post(1)], cursor: null });
  asks[0].answer({ seq: 10, reset: true, latest: 3 });
  await vi.advanceTimersByTimeAsync(1000);
});
afterEach(() => { stop(); vi.unstubAllGlobals(); vi.useRealTimers(); });

it('asks for the number first, then waits from it, one request at a time and a second apart', async () => {
  expect(asks.map((a) => a.url)).toEqual(['/api/live', '/api/live?since=10']);
  expect(h.channelFeed).toHaveBeenCalledTimes(1); // what the feed missed before the first number
  h.channelFeed.mockResolvedValue({ posts: [post(4), post(3), post(2)], cursor: null });
  asks[1].answer({ seq: 11, posts: [post(2), post(4)], gone: [1], topics: {}, latest: 4 });
  await settle();
  expect(channel.feed!.map((p) => p.id)).toEqual([4, 3, 2]);
  expect(channel.visit).toEqual({ latest: 4, seen: 3 }); // the tab's dot
  expect(asks).toHaveLength(2);
  await vi.advanceTimersByTimeAsync(1000);
  expect(asks[2].url).toBe('/api/live?since=11');
});

it('reloads the server rank for a new team publication but keeps comment updates in place', async () => {
  pages.new.posts = [post(1), post(3, { comments: 2 })];
  h.channelFeed.mockClear().mockResolvedValue({ posts: [post(1), post(4, { topic: 'team' }), post(3, { comments: 2 })], cursor: null });
  asks[1].answer({ seq: 11, posts: [post(4, { topic: 'team' })], gone: [], topics: {}, latest: 4 });
  await vi.advanceTimersByTimeAsync(1000);
  expect(channel.feed!.map((p) => p.id)).toEqual([1, 4, 3]);
  expect(h.channelFeed).toHaveBeenCalledTimes(1);
  asks[2].answer({ seq: 12, posts: [post(1, { comments: 1 })], gone: [], topics: {}, latest: 4 });
  await settle();
  expect(channel.feed!.map((p) => p.id)).toEqual([1, 4, 3]);
  expect(channel.feed![0].comments).toBe(1);
  expect(h.channelFeed).toHaveBeenCalledTimes(1);
});

it('drops the line in the background and asks from the same number the moment it is back', async () => {
  doc.hidden = true; doc.dispatchEvent(new Event('visibilitychange'));
  await vi.advanceTimersByTimeAsync(600_000);
  expect(asks[1].signal.aborted).toBe(true);
  expect(asks).toHaveLength(2);
  doc.hidden = false; doc.dispatchEvent(new Event('visibilitychange'));
  await settle();
  expect(asks[2].url).toBe('/api/live?since=10');
  h.activated(); // Telegram's own "back", the page never hidden: that line may be dead too
  await settle();
  expect(asks[2].signal.aborted).toBe(true);
  expect(asks[3].url).toBe('/api/live?since=10');
});

it('asks nothing while Telegram is minimized with the page never hidden', async () => {
  h.deactivated();
  await vi.advanceTimersByTimeAsync(600_000);
  expect(asks[1].signal.aborted).toBe(true);
  expect(asks).toHaveLength(2);
  h.activated();
  await settle();
  expect(asks[2].url).toBe('/api/live?since=10');
});

it('asks further and further apart while the server is down, and at once when the network is back', async () => {
  asks[1].fail(); await vi.advanceTimersByTimeAsync(1000);
  expect(asks).toHaveLength(3);
  asks[2].fail(502); await settle();
  expect(asks).toHaveLength(3);
  await vi.advanceTimersByTimeAsync(2000);
  for (let i = 3; i < 9; i++) { asks[i].fail(503); await vi.advanceTimersByTimeAsync(30_000); }
  asks[9].fail(503); await settle();
  expect(asks).toHaveLength(10);
  dispatchOnline(); await settle();
  expect(asks).toHaveLength(11);
});
const dispatchOnline = () => h.activated(); // the same `again` the window's online event calls

it('reads a whole list again a little later, never under a reader; an open screen hears its own part', async () => {
  const heard: unknown[] = [], off = hear((news) => heard.push(news.topics));
  doc.scrolled = 900;
  asks[1].answer({ seq: 12, posts: [], gone: [], topics: { ev: [0], po: [0], ce: [7] } });
  await vi.advanceTimersByTimeAsync(20_000);
  expect(h.loadEvents).not.toHaveBeenCalled();
  doc.scrolled = 0;
  await vi.advanceTimersByTimeAsync(3000);
  expect(h.loadEvents).toHaveBeenCalledTimes(1);
  expect(h.loadPublicPosts).toHaveBeenCalledTimes(1);
  expect(heard).toEqual([{ ev: [0], po: [0], ce: [7] }]);
  off();
});

it('asks the feed itself while my own post waits for a moderator: that verdict is told to nobody else', async () => {
  pages.new.posts = [post(5, { mine: true, status: 'held', msg: null }), post(3)];
  h.channelFeed.mockClear().mockResolvedValue({ posts: [post(3)], cursor: null });
  asks[1].answer({ seq: 10, posts: [], gone: [], topics: {} });
  await settle();
  expect(h.channelFeed).toHaveBeenCalledTimes(1);
  expect(channel.feed!.map((p) => p.id)).toEqual([3]);
});

it('asks again for my own post hidden before it reached the channel, till its reason comes', async () => {
  const at = Date.now() / 1000, mine = (more: Partial<ChannelFeedPost>) => { pages.new.posts = [post(5, { mine: true, at, msg: null, ...more })]; };
  await vi.advanceTimersByTimeAsync(25_000);
  const calls = h.channelFeed.mock.calls.length;
  mine({});
  asks[1].answer({ seq: 10, posts: [], gone: [], topics: {} }); await vi.advanceTimersByTimeAsync(25_000);
  expect(h.channelFeed).toHaveBeenCalledTimes(calls + 1);
  mine({ status: 'hidden', review: { kind: 'threat', explain: { quote: null, reason: 'x', fix: null } } });
  asks[2].answer({ seq: 10, posts: [], gone: [], topics: {} }); await vi.advanceTimersByTimeAsync(25_000);
  expect(h.channelFeed).toHaveBeenCalledTimes(calls + 1);
  mine({ at: at - 3600 }); // a banned author's never goes out: not asked for ever
  asks[3].answer({ seq: 10, posts: [], gone: [], topics: {} }); await settle();
  expect(h.channelFeed).toHaveBeenCalledTimes(calls + 1);
});


it('invalidates older pages and reloads events and news on recovery without topics', async () => {
  pages.new.posts = [post(3), post(2), post(1)];
  pages.new.paging = true; pages.new.cursor = 'old';
  h.channelFeed.mockResolvedValue({ posts: [post(4), post(3)], cursor: 'fresh' });
  asks[1].answer({ seq: 50, reset: true, latest: 4 });
  await vi.advanceTimersByTimeAsync(8000);
  expect(pages.new.posts?.map((p) => p.id)).toEqual([4, 3]);
  expect(pages.new.paging).toBe(false);
  expect(pages.new.cursor).toBe('fresh');
  expect(h.loadEvents).toHaveBeenCalledTimes(1);
  expect(h.loadPublicPosts).toHaveBeenCalledTimes(1);
  expect(h.loadNews).toHaveBeenCalledWith(true);
  expect(h.loadCastings).toHaveBeenCalledTimes(1);
});

it('keeps the older pages under a reader after a recovery until they are back at the top', async () => {
  pages.new.posts = [post(3), post(2), post(1)]; pages.new.paging = true; pages.new.cursor = 'old';
  h.channelFeed.mockResolvedValue({ posts: [post(4), post(3)], cursor: 'fresh' });
  doc.scrolled = 900;
  asks[1].answer({ seq: 50, reset: true });
  await vi.advanceTimersByTimeAsync(12_000);
  expect(pages.new.posts?.map((p) => p.id)).toEqual([4, 3, 2, 1]);
  doc.scrolled = 0;
  await vi.advanceTimersByTimeAsync(3000);
  expect(pages.new.posts?.map((p) => p.id)).toEqual([4, 3]);
});

it('retries a failed recovery refresh without keeping the missed older pages', async () => {
  pages.new.posts = [post(3), post(1)]; pages.new.paging = true; pages.new.cursor = 'old';
  h.channelFeed.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ posts: [post(3)], cursor: 'fresh' });
  asks[1].answer({ seq: 50, reset: true });
  await settle();
  expect(pages.new.failed).toBe(true);
  await vi.advanceTimersByTimeAsync(10_000);
  expect(pages.new.posts?.map((p) => p.id)).toEqual([3]);
  expect(pages.new.failed).toBe(false);
});

it('keeps older pages on the initial handshake without scheduling whole-list reloads', async () => {
  stop();
  pages.new.posts = [post(3), post(2), post(1)]; pages.new.paging = true; pages.new.cursor = 'old';
  h.channelFeed.mockResolvedValue({ posts: [post(4), post(3)], cursor: 'fresh' });
  stop = wire();
  asks.at(-1)!.answer({ seq: 50, reset: true });
  await vi.advanceTimersByTimeAsync(8000);
  expect(pages.new.posts?.map((p) => p.id)).toEqual([4, 3, 2, 1]);
  expect(pages.new.cursor).toBe('fresh');
  expect(h.loadEvents).not.toHaveBeenCalled();
  expect(h.loadNews).not.toHaveBeenCalled();
});
