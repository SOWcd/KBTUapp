// The Forum feed's refresh and the live cards against my own changes: a refresh asked before my delete must not bring the post back.
import { beforeEach, expect, it, vi } from 'vitest';

const { setChannelReaction, voteChannelPoll, channelPost, setChannelComing, channelVisit, saveVisit } = vi.hoisted(() => ({
  setChannelReaction: vi.fn(), voteChannelPoll: vi.fn(), channelPost: vi.fn(), setChannelComing: vi.fn(), channelVisit: vi.fn(), saveVisit: vi.fn(),
}));
let answer: (v: unknown) => void = () => {};
let fail: (error: Error) => void = () => {};
vi.mock('../api', async () => ({ ApiErr: (await import('../api/errors')).ApiErr, api: { setChannelReaction, voteChannelPoll, channelPost, setChannelComing, channelVisit, markChannelSeen: saveVisit, channelFeed: () => new Promise((done, reject) => { answer = done; fail = reject; }) } }));
import { channel, channelUnread, latestChannelMsg, loadChannel, markChannelSeen, pages, touched, watchChannelVisit } from './channel.svelte';
import { applyLive, discardUnsent, loadOlder, refreshChannel, pendingReactions, pendingVotes, toggleComing, toggleReaction, unsent, votePoll } from './channelActions.svelte';
import type { ChannelFeedPost, ChannelReactions, ChannelPoll, ChannelVisit } from '../api';
import { hit } from '../search';
import { channelReadFrom } from '../../screens/forum/read';
import { ApiErr } from '../api';

const page = (posts: ChannelFeedPost[], cursor: string | null = null) => ({ posts, cursor });

const post = (id: number): ChannelFeedPost => ({ id, body: 'x', status: 'live', at: 0, msg: id, anon: false, nick: null, sign: 'A', mine: true, person: null, comments: 0, thread: null, faces: [], reactions: [], hearts: 0, hearted: false, hot: false, photos: [] });

beforeEach(async () => {
  const reset = refreshChannel(); answer(page([])); await reset;
});

it('drops a refresh that was asked before my delete', async () => {
  channel.feed = [post(1), post(2)];
  const asked = loadChannel(), stale = answer;       // a refresh, in flight
  channel.feed = channel.feed!.filter((p) => p.id !== 1); touched();  // I delete post 1
  stale(page([post(1), post(2)]));                         // the server's answer from before the delete: dropped, asked again
  await vi.waitFor(() => expect(answer).not.toBe(stale));
  expect(channel.feed!.map((p) => p.id)).toEqual([2]);
  answer(page([post(2)])); await asked;
  expect(channel.feed!.map((p) => p.id)).toEqual([2]);
  const next = loadChannel(); answer(page([post(2)])); await next;  // the next refresh lands as usual
  expect(channel.feed!.map((p) => p.id)).toEqual([2]);
});

it('shows new posts after "Show earlier" too: the fresh first page goes over the top, the older pages stay', async () => {
  // was: once an older page was opened, every refresh until the tab was left was thrown away, so no new post ever came
  channel.feed = null;
  let next = refreshChannel(); answer(page([post(6), post(5)], 'p.2')); await next;
  const more = loadOlder(); answer(page([post(4), post(3)], 'p.4')); await more;
  applyLive([], [6]);
  next = loadChannel(); answer(page([post(7), post(5)], 'q.2')); await next;  // 7 is new, 6 was deleted
  expect(channel.feed!.map((p) => p.id)).toEqual([7, 5, 4, 3]);
  expect(channel.more).toBe(true);
  expect(pages.new.cursor).toBe('q.2');
  let older = loadOlder(); answer(page([post(4), post(3)], 'q.4')); await older;
  older = loadOlder(); answer(page([post(2)])); await older;
  expect(channel.feed!.map((p) => p.id)).toEqual([7, 5, 4, 3, 2]);
  next = loadChannel(); answer(page([post(99), post(98)], 'r.2')); await next;  // a hole of unread pages between: starts over
  expect(channel.feed!.map((p) => p.id)).toEqual([99, 98]);
  expect(channel.more).toBe(true);
  next = refreshChannel(); answer(page([post(8), post(7)], 's.2')); await next;
  expect(channel.feed!.map((p) => p.id)).toEqual([8, 7]);
});

it('puts live cards where they stand in the channel, in every feed that shows them', async () => {
  const stand = { ...post(-5), msg: null };
  pages.new.posts = [stand, post(9), post(7)]; pages.new.cursor = 'more';
  pages.market = { posts: [], cursor: null, paging: false, request: 0, failed: false, tail: [] };
  const kept = pages.new.posts[2];
  applyLive([{ ...post(8), tag: 'market' }, post(3), { ...post(9), comments: 2 }, post(7)], []);
  expect(channel.feed!.map((p) => p.id)).toEqual([-5, 9, 8, 7]);  // 3 is under the last page read: it comes with it
  expect(channel.feed![1].comments).toBe(2);
  expect(channel.feed![3]).toBe(kept);  // unchanged: the same row
  expect(pages.market.posts!.map((p) => p.id)).toEqual([8]);
  applyLive([], [8]);
  expect(channel.feed!.map((p) => p.id)).toEqual([-5, 9, 7]);
  expect(pages.market.posts).toEqual([]);
  delete pages.market;
});

it('keeps lifted cards in place through live counts, then takes their new rank on reload', async () => {
  pages.new.posts = [post(2), { ...post(9), comments: 1 }, post(7)];
  pages.new.cursor = 'old.3';
  const kept = pages.new.posts[2];
  applyLive([{ ...post(2), comments: 1 }, { ...post(9), hearts: 1 }], []);
  expect(channel.feed!.map((p) => p.id)).toEqual([2, 9, 7]);
  expect(channel.feed![2]).toBe(kept);
  const reload = loadChannel(); answer(page([post(7), post(9), { ...post(2), comments: 1 }])); await reload;
  expect(channel.feed!.map((p) => p.id)).toEqual([7, 9, 2]);
});

it('follows a fresh snapshot despite an old lifted overlap, without gaps, repeats or a misordered tail', async () => {
  let next = refreshChannel(); answer(page([post(1), post(8)], 'old.2')); await next;
  next = loadOlder().then(() => true); answer(page([post(7), post(6)], 'old.4')); await next;
  next = loadChannel(); answer(page([post(1), post(12)], 'fresh.2')); await next;
  expect(channel.feed!.map((p) => p.id)).toEqual([1, 12, 8, 7, 6]);
  expect(pages.new.cursor).toBe('fresh.2');
  const more = loadOlder();
  applyLive([post(13)], [7]); // changing the retained tail cannot move a positional insertion index
  answer(page([post(11), post(10)], 'fresh.4')); await more;
  expect(channel.feed!.map((p) => p.id)).toEqual([13, 1, 12, 11, 10, 8, 6]);
  expect(pages.new.cursor).toBe('fresh.4');
  const end = loadOlder(); answer(page([post(9), post(8), post(5)])); await end;
  expect(channel.feed!.map((p) => p.id)).toEqual([13, 1, 12, 11, 10, 9, 8, 5]); // 6 also disappeared from the new snapshot
  expect(pages.new.tail).toEqual([]);
  expect(channel.more).toBe(false);
});

it('finds the newest publication and read separator past an already-read lifted post', () => {
  const posts = [post(2), { ...post(9), anon: true }, post(8), post(4), post(3)];
  expect(latestChannelMsg(posts)).toBe(9);
  expect(latestChannelMsg([...posts, { ...post(20), status: 'held' }])).toBe(9);
  expect(channelReadFrom(posts, 5)).toBe(4);
  expect(channelReadFrom([post(2), { ...post(9), anon: true }], 5)).toBeNull();
  expect(channelReadFrom([post(2), post(9), post(4)], 5)).toBeNull(); // only my signed post is new
  expect(channelReadFrom(posts, null)).toBeNull();
});

it('keeps newer publications unread after only an older lifted row was seen', async () => {
  channel.visit = { seen: 1, latest: 9 };
  saveVisit.mockReset().mockResolvedValue(undefined);
  await markChannelSeen(2);
  expect(saveVisit).toHaveBeenLastCalledWith(2);
  expect(channel.visit).toEqual({ seen: 2, latest: 9 });
  expect(channelUnread()).toBe(true);
  await markChannelSeen(9);
  expect(channelUnread()).toBe(false);
  channel.visit = null;
  saveVisit.mockReset();
});

it('keeps the news that came while an older read was on its way', async () => {
  pages.new.posts = [post(5), post(4)]; pages.new.cursor = null;
  const read = loadChannel();
  applyLive([post(6)], [4]);
  answer(page([post(5), post(4)])); await read;  // read before both: the new post stays, the deleted one doesn't come back
  expect(channel.feed!.map((p) => p.id)).toEqual([6, 5]);
  const next = loadChannel(); answer(page([post(7), post(6)])); await next;  // and that news is spent
  expect(channel.feed!.map((p) => p.id)).toEqual([7, 6]);
});

it('lets the real card replace one marked "not sent" whose answer was only lost', () => {
  pages.new.posts = [{ ...post(-5), msg: null, body: 'Hello' }, { ...post(-6), msg: null, body: 'Other' }]; pages.new.cursor = null;
  unsent[-5] = unsent[-6] = () => {};
  applyLive([{ ...post(12), body: 'Hello', mine: false }], []);
  expect(channel.feed!.map((p) => p.id)).toEqual([-5, -6, 12]);  // someone else's same words are not mine
  applyLive([{ ...post(13), body: 'Hello' }], []);
  expect(channel.feed!.map((p) => p.id)).toEqual([-6, 13, 12]);
  discardUnsent(-6);
  expect(channel.feed!.map((p) => p.id)).toEqual([13, 12]);
  expect(Object.keys(unsent)).toEqual([]);
});

it('keeps a photo retry until its own ordered attachments arrive', () => {
  const photos = [1, 2].map((id) => ({ id, url: '', thumb: '', w: 1, h: 1, blur: '' }));
  pages.new.posts = [{ ...post(-5), msg: null, photos }];
  unsent[-5] = () => {};
  applyLive([{ ...post(11), photos: [...photos].reverse() }, { ...post(12), photos: [] }], []);
  expect(unsent[-5]).toBeDefined();
  expect(pages.new.posts!.some((p) => p.id === -5)).toBe(true);
  applyLive([{ ...post(13), photos }], []);
  expect(unsent[-5]).toBeUndefined();
  expect(pages.new.posts!.some((p) => p.id === -5)).toBe(false);
});

it('searches further pages with the same query', async () => {
  const query = 'chess';
  const matches = () => (channel.feed ?? []).filter((p) => hit(query, [p.body]));
  const first = refreshChannel(); answer(page([{ ...post(6), body: 'Book club' }], 'search.next')); await first;
  expect(matches()).toEqual([]);
  expect(channel.more).toBe(true); // only the loaded posts have been searched
  const more = loadOlder();
  expect(matches()).toEqual([]);
  answer(page([{ ...post(4), body: 'Chess tournament' }], 'search.last')); await more;
  expect(matches().map((p) => p.id)).toEqual([4]);
  const last = loadOlder(); answer(page([{ ...post(2), body: 'Chess practice' }])); await last;
  expect(matches().map((p) => p.id)).toEqual([4, 2]);
  expect(channel.more).toBe(false);
});

it('leaves the feed as it is when a refresh brings the same posts (no rebuild, no flip measuring)', async () => {
  channel.feed = null;
  let next = loadChannel(); answer(page([post(2), post(1)])); await next;
  const before = channel.feed;
  next = loadChannel(); answer(page([post(2), post(1)])); await next;
  expect(channel.feed).toBe(before);
  next = loadChannel(); answer(page([{ ...post(2), comments: 1 }, post(1)])); await next;  // a count moved: set
  expect(channel.feed).not.toBe(before);
});

const reactions = (pick: string | null, picks: ChannelReactions['picks']): ChannelReactions => ({
  pick, picks, hearts: picks.reduce((n, p) => n + p.n, 0), hearted: pick !== null,
});
const heart = '\u2764\ufe0f', fire = '\u{1f525}';
const poll = (change: Partial<ChannelPoll> = {}): ChannelPoll => ({
  options: ['Morning', 'Evening'], days: 1, closes: Math.floor(Date.now() / 1000) + 86400,
  closed: false, voted: false, total: 3, counts: null, ...change,
});

it('keeps rapid emoji switches optimistic through a feed refresh and sends the final selection', async () => {
  let confirm!: (result: ChannelReactions) => void;
  setChannelReaction.mockReset().mockImplementation(() => new Promise<ChannelReactions>((resolve) => { confirm = resolve; }));
  channel.feed = [{ ...post(7), ...reactions(null, []) }];
  const row = channel.feed[0];
  const saving = toggleReaction(row, heart);
  expect(pendingReactions[7]).toEqual(reactions(heart, [{ emoji: heart, n: 1 }]));
  await toggleReaction(row, fire);
  expect(pendingReactions[7]).toEqual(reactions(fire, [{ emoji: fire, n: 1 }]));
  const refresh = loadChannel();
  answer(page([{ ...post(7), ...reactions(null, [{ emoji: heart, n: 3 }]) }]));
  await refresh;
  confirm(reactions(heart, [{ emoji: heart, n: 4 }]));
  await Promise.resolve();
  expect(setChannelReaction.mock.calls).toEqual([[7, heart], [7, fire]]);
  expect(pendingReactions[7]).toEqual(reactions(fire, [{ emoji: heart, n: 3 }, { emoji: fire, n: 1 }]));
  confirm(reactions(fire, [{ emoji: heart, n: 3 }, { emoji: fire, n: 1 }]));
  await saving;
  expect(pendingReactions[7]).toBeUndefined();
  expect(channel.feed[0]).toMatchObject({ pick: fire, hearts: 4 });
  setChannelReaction.mockResolvedValueOnce(reactions(null, [{ emoji: heart, n: 3 }]));
  await toggleReaction(channel.feed[0], fire);
  expect(setChannelReaction).toHaveBeenLastCalledWith(7, null);
  expect(channel.feed[0]).toMatchObject({ pick: null, hearts: 3 });
});

it('restores the last confirmed emoji if a queued switch fails without replacing unrelated data', async () => {
  let confirm!: (result: ChannelReactions) => void;
  setChannelReaction.mockReset().mockImplementationOnce(() => new Promise((resolve) => { confirm = resolve; }))
    .mockRejectedValueOnce(new Error('offline'));
  channel.feed = [{ ...post(8), ...reactions(null, []) }];
  const saving = toggleReaction(channel.feed[0], heart);
  await toggleReaction(channel.feed[0], fire);
  channel.feed[0].comments = 2;
  const failed = expect(saving).rejects.toThrow('offline');
  confirm(reactions(heart, [{ emoji: heart, n: 1 }]));
  await failed;
  expect(pendingReactions[8]).toBeUndefined();
  expect(channel.feed[0]).toMatchObject({ pick: heart, hearts: 1, comments: 2 });
});

it('sends the last tap when the one before it failed', async () => {
  let refuse!: (e: Error) => void;
  setChannelReaction.mockReset().mockImplementationOnce(() => new Promise((_, reject) => { refuse = reject; }))
    .mockResolvedValueOnce(reactions(heart, [{ emoji: heart, n: 1 }]));
  channel.feed = [{ ...post(8), ...reactions(null, []) }];
  const saving = toggleReaction(channel.feed[0], fire);
  await toggleReaction(channel.feed[0], heart);
  refuse(new Error('offline'));
  await saving;
  expect(setChannelReaction.mock.calls).toEqual([[8, fire], [8, heart]]);
  expect(pendingReactions[8]).toBeUndefined();
  expect(channel.feed[0]).toMatchObject({ pick: heart, hearts: 1 });
});

it('blocks a duplicate vote immediately and keeps hidden counts hidden through refreshes', async () => {
  let confirm!: (result: ChannelPoll) => void;
  voteChannelPoll.mockReset().mockImplementationOnce(() => new Promise((resolve) => { confirm = resolve; }));
  channel.feed = [{ ...post(9), poll: poll() }];
  const row = channel.feed[0], saving = votePoll(row, 1);
  expect(pendingVotes[9]).toMatchObject({ voted: true, total: 3, counts: null });
  await votePoll(row, 0);
  const refresh = loadChannel();
  answer(page([{ ...post(9), poll: poll({ total: 4 }) }]));
  await refresh;
  await votePoll(channel.feed[0], 0);
  expect(voteChannelPoll.mock.calls).toEqual([[9, 1]]);
  confirm(poll({ voted: true, total: 4 }));
  await saving;
  expect(pendingVotes[9]).toBeUndefined();
  expect(channel.feed[0].poll).toMatchObject({ voted: true, total: 4, counts: null });
  await votePoll(channel.feed[0], 0);
  expect(voteChannelPoll).toHaveBeenCalledTimes(1);
});

it('accepts only server counts, drops stale refreshes and updates a shared post outside the feed', async () => {
  let confirm!: (result: ChannelPoll) => void;
  voteChannelPoll.mockReset().mockImplementationOnce(() => new Promise((resolve) => { confirm = resolve; }));
  const row = { ...post(10), poll: poll({ total: 4 }) };
  const saving = votePoll(row, 0);
  const refresh = loadChannel();
  const result = poll({ voted: true, total: 5, counts: [3, 2] });
  confirm(result);
  await saving;
  const stale = answer;
  stale(page([{ ...post(10), poll: poll() }]));
  await vi.waitFor(() => expect(answer).not.toBe(stale)); // dropped, asked again
  answer(page([]));
  await refresh;
  expect(row.poll).toEqual(result);
  expect(channel.feed).toEqual([]);
});

it('rolls back a failed vote and allows retry without saving a choice locally', async () => {
  voteChannelPoll.mockReset().mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(poll({ voted: true, total: 4 }));
  channel.feed = [{ ...post(11), poll: poll() }];
  await expect(votePoll(channel.feed[0], 0)).rejects.toThrow('offline');
  expect(pendingVotes[11]).toBeUndefined();
  expect(channel.feed[0].poll).toMatchObject({ voted: false, total: 3, counts: null });
  await votePoll(channel.feed[0], 1);
  expect(channel.feed[0].poll).toMatchObject({ voted: true, counts: null });
});

it('reconciles a vote already cast on another device without exposing its option', async () => {
  const conflict = new ApiErr('conflict', 'voted');
  voteChannelPoll.mockReset().mockRejectedValueOnce(conflict);
  channelPost.mockResolvedValueOnce({ ...post(12), poll: poll({ voted: true, total: 4 }) });
  channel.feed = [{ ...post(12), poll: poll() }];
  await expect(votePoll(channel.feed[0], 0)).rejects.toBe(conflict);
  expect(channel.feed[0].poll).toMatchObject({ voted: true, counts: null });
  await votePoll(channel.feed[0], 1);
  expect(voteChannelPoll).toHaveBeenCalledTimes(1);
});

it('does not vote on closed, expired, unpublished, held or already-voted polls', async () => {
  voteChannelPoll.mockReset();
  for (const row of [
    { ...post(1), poll: poll({ closed: true }) }, { ...post(2), poll: poll({ closes: 1 }) },
    { ...post(3), poll: poll({ closes: null }) }, { ...post(4), poll: poll({ voted: true }) },
    { ...post(5), msg: null, poll: poll() }, { ...post(6), status: 'held' as const, poll: poll() },
  ]) await votePoll(row, 0);
  expect(voteChannelPoll).not.toHaveBeenCalled();
});

it('serializes attendance taps when withdrawal would otherwise arrive before the coming write', async () => {
  vi.useFakeTimers();
  let serverComing = false;
  setChannelComing.mockReset().mockImplementation((_id: number, me: boolean) => new Promise((done) => {
    setTimeout(() => { serverComing = me; done({ me, coming: 3 + Number(me) }); }, me ? 100 : 1);
  }));
  const help = { until: 999, coming: 3, me: false };
  channel.feed = [{ ...post(7), help }];
  pages.new.posts = [{ ...post(7), help }];
  const row = channel.feed[0];
  try {
    const saving = toggleComing(row);
    expect(row.help).toMatchObject({ coming: 4, me: true });
    await toggleComing(pages.new.posts[0]);
    expect(setChannelComing.mock.calls).toEqual([[7, true]]);
    expect(channel.feed[0].help).toMatchObject({ coming: 3, me: false });
    await vi.advanceTimersByTimeAsync(100);
    expect(setChannelComing.mock.calls).toEqual([[7, true], [7, false]]);
    expect(channel.feed[0].help).toMatchObject({ coming: 3, me: false });
    await vi.advanceTimersByTimeAsync(1);
    await saving;
    expect(serverComing).toBe(false);
    expect(row.help).toMatchObject({ coming: 3, me: false });
    expect(pages.new.posts[0].help).toEqual(row.help);
  } finally { vi.useRealTimers(); }
});

it('coalesces attendance taps to the latest choice and allows another post to save independently', async () => {
  let confirm!: (value: { me: boolean; coming: number }) => void;
  setChannelComing.mockReset().mockImplementation((id: number) => id === 7
    ? new Promise((done) => { confirm = done; }) : Promise.resolve({ me: true, coming: 1 }));
  channel.feed = [7, 8].map((id) => ({ ...post(id), help: { until: 999, coming: 0, me: false } }));
  const row = channel.feed[0], saving = toggleComing(row);
  await toggleComing(row);
  await toggleComing(row);
  await toggleComing(channel.feed[1]);
  expect(setChannelComing.mock.calls).toEqual([[7, true], [8, true]]);
  confirm({ me: true, coming: 4 });
  await saving;
  expect(setChannelComing).toHaveBeenCalledTimes(2);
  expect(channel.feed[0].help).toMatchObject({ me: true, coming: 4 });
});

it('restores the last confirmed attendance if the follow-up write fails, then allows retry', async () => {
  let confirm!: (value: { me: boolean; coming: number }) => void;
  setChannelComing.mockReset().mockImplementationOnce(() => new Promise((done) => { confirm = done; }))
    .mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ me: false, coming: 3 });
  channel.feed = [{ ...post(7), help: { until: 999, coming: 0, me: false } }];
  const saving = toggleComing(channel.feed[0]);
  await toggleComing(channel.feed[0]);
  const failed = expect(saving).rejects.toThrow('offline');
  confirm({ me: true, coming: 4 });
  await failed;
  expect(channel.feed[0].help).toMatchObject({ me: true, coming: 4 });
  await toggleComing(channel.feed[0]);
  expect(channel.feed[0].help).toMatchObject({ me: false, coming: 3 });
});

it('shows unread publications without marking a prefetch, and keeps a visit through a stale poll', async () => {
  vi.useFakeTimers();
  const page = Object.assign(new EventTarget(), { hidden: false });
  vi.stubGlobal('document', page);
  channelVisit.mockResolvedValueOnce({ latest: 90, seen: 80 });
  const stop = watchChannelVisit();
  try {
    await Promise.resolve();
    expect(channelUnread()).toBe(true);
    expect(saveVisit).not.toHaveBeenCalled();

    let finishPoll!: (v: ChannelVisit) => void;
    channelVisit.mockImplementationOnce(() => new Promise((done) => { finishPoll = done; }));
    page.dispatchEvent(new Event('visibilitychange'));
    let saved!: () => void;
    saveVisit.mockImplementationOnce(() => new Promise<void>((done) => { saved = done; }));
    const marking = markChannelSeen(90);
    expect(channelUnread()).toBe(false); // leave the Forum while the write is in flight
    saved();
    await marking;
    finishPoll({ latest: 91, seen: 80 });
    await Promise.resolve();
    expect(channel.visit).toEqual({ latest: 91, seen: 90 });
    expect(channelUnread()).toBe(true);

    saveVisit.mockRejectedValueOnce(new Error('offline'));
    await markChannelSeen(91);
    expect(channelUnread()).toBe(true);
    page.hidden = true;
    await vi.advanceTimersByTimeAsync(30_000);
    expect(channelVisit).toHaveBeenCalledTimes(2);
  } finally {
    stop();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
  expect(channelUnread()).toBe(false);
});

it('keeps a failed first load unknown and clears the error when retry returns an empty feed', async () => {
  channel.feed = null;
  const first = loadChannel(); fail(new Error('offline'));
  expect(await first).toBe(false);
  expect(channel.feed).toBeNull();
  expect(pages.new.failed).toBe(true);
  const retry = refreshChannel();
  expect(pages.new.failed).toBe(false);
  expect(channel.feed).toBeNull();
  answer(page([]));
  expect(await retry).toBe(true);
  expect(channel.feed).toEqual([]);
  expect(pages.new.failed).toBe(false);
});

it.each([{ posts: [] }, { posts: [post(7)] }])('retains a cached feed when refresh fails: %j', async ({ posts }) => {
  channel.feed = posts;
  const cached = channel.feed;
  const refresh = refreshChannel(); fail(new Error('offline'));
  expect(await refresh).toBe(false);
  expect(channel.feed).toBe(cached);
});

it('does not let an older failed request mark a successful refresh as failed', async () => {
  channel.feed = null;
  const first = loadChannel(), rejectFirst = fail;
  const second = refreshChannel(); answer(page([post(8)])); await second;
  rejectFirst(new Error('offline')); await first;
  expect(pages.new.failed).toBe(false);
  expect((channel.feed as { id: number }[] | null)?.map((p) => p.id)).toEqual([8]);
});
