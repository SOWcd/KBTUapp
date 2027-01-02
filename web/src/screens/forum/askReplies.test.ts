import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { ScriptTarget, transpileModule } from 'typescript';
import { beforeEach, expect, it, vi } from 'vitest';

const h = vi.hoisted(() => ({
  waiting: [] as (() => unknown)[], tg: true, can: true,
  me: { canDm: false, settings: { nForumComments: true } } as { canDm: boolean; settings: { nForumComments: boolean } },
  dmOn: vi.fn(), count: vi.fn(), say: vi.fn(), write: vi.fn(), push: vi.fn(),
}));
vi.mock('../../lib/api', async () => ({ ApiErr: (await import('../../lib/api/errors')).ApiErr, api: { dmOn: h.dmOn } }));
vi.mock('../../lib/state/session.svelte', () => ({ session: h, loadMe: vi.fn(), areaOn: () => true, asStudent: vi.fn() }));
vi.mock('../../lib/state/ui.svelte', () => ({ close: vi.fn(), overlays: [], say: h.say, moment: (f: () => unknown) => { h.waiting.push(f); } }));
vi.mock('../../lib/i18n/index.svelte', () => ({ t: (k: string) => k, tn: (k: string) => k, i18n: { lang: 'en' } }));
vi.mock('../../lib/tg', () => ({ tg: { initData: '' }, haptic: { ok: vi.fn() }, get inTelegram() { return h.tg; }, canAskWrite: () => h.tg && h.can, requestWriteAccess: h.write }));
vi.mock('../../lib/webpush.svelte', () => ({ pushOfferable: () => true, offerWebPush: h.push }));
vi.mock('../../lib/stats', () => ({ count: h.count, timed: vi.fn() }));
vi.mock('../../ui/burst', () => ({ burst: vi.fn() }));
vi.mock('../../lib/state/sheets', () => ({ sheets: {} }));
vi.mock('../../lib/teamConsent', () => ({ TEAM_CONSENT: 'test', teamConsentOk: vi.fn() }));
vi.mock('../../lib/state/staffAccess.svelte', () => ({ onStaffLoss: vi.fn(), staffStill: vi.fn() }));

import { askDm, askReplies } from '../../lib/state/going';

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal('localStorage', { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, v); }, removeItem: (k: string) => { kept.delete(k); } });
  vi.clearAllMocks();
  Object.assign(h, { waiting: [], tg: true, can: true, me: { canDm: false, settings: { nForumComments: true } } });
  h.write.mockResolvedValue(false);
  h.dmOn.mockImplementation(async () => ({ ...h.me, canDm: true }));
});
const free = async () => { for (const show of h.waiting.splice(0)) await show(); };

it.each(['post', 'comment'] as const)('a %s asks once, when nothing is open over the app', async (moment) => {
  askReplies(moment);
  expect(h.write).not.toHaveBeenCalled();
  await free();
  expect(h.say).toHaveBeenCalledWith('dm.whyReply', expect.any(String));
  askReplies(moment);
  await free();
  expect(h.write).toHaveBeenCalledTimes(1);
  expect(h.count.mock.calls).toEqual([[`reach.tg.ask.${moment}`]]); // refused: no "ok"
});

it('a comment never asks again after a post did', async () => {
  askReplies('post');
  await free();
  askReplies('comment');
  await free();
  expect(h.write).toHaveBeenCalledTimes(1);
});

it('a yes is counted and told to the server', async () => {
  h.write.mockResolvedValue(true);
  askReplies('post');
  await free();
  expect(h.count.mock.calls).toEqual([['reach.tg.ask.post'], ['reach.tg.ok.post']]);
  expect(h.dmOn).toHaveBeenCalledTimes(1);
  expect(h.me.canDm).toBe(true);
});

it.each([
  ['the bot may write already', () => { h.me.canDm = true; }],
  ["the replies' switch is off", () => { h.me.settings.nForumComments = false; }],
  ['an old Telegram', () => { h.can = false; }],
  ['outside Telegram', () => { h.tg = false; }],
])('never asked: %s', async (_, set) => {
  set();
  askReplies('comment');
  expect(h.waiting).toEqual([]);
});

it('a push never promises replies', async () => {
  h.tg = false;
  await askDm(undefined, false, 'comment');
  expect(h.push).not.toHaveBeenCalled();
  await askDm(undefined, false, 'join');
  expect(h.push).toHaveBeenCalledExactlyOnceWith('dm.pushJoin');
});

it('the home-screen app asks for push even when the bot may write (its messages are not push)', async () => {
  h.tg = false; h.me.canDm = true;
  await askDm(undefined, false, 'friend');
  expect(h.push).toHaveBeenCalledExactlyOnceWith('dm.pushFriend');
});

it('in Telegram, a bot that may write already is not asked again', async () => {
  h.me.canDm = true;
  await askDm(undefined, true);
  expect(h.write).not.toHaveBeenCalled();
});

// the three ways to send, each run from its own file without mounting the screen
function sender(file: string, from: string, to: string, name: string, context: Record<string, unknown>) {
  const source = readFileSync(new URL(file, import.meta.url), 'utf8'), start = source.indexOf(from), end = source.indexOf(to, start);
  if (start < 0 || end < 0) throw new Error(`${file}: ${name} not found`);
  const code = transpileModule(`${source.slice(start, end)}\nglobalThis.action = ${name};`, { compilerOptions: { target: ScriptTarget.ESNext } }).outputText;
  const all: Record<string, unknown> = { say: vi.fn(), t: (k: string) => k, haptic: { ok: vi.fn(), error: vi.fn(), select: vi.fn() }, count: vi.fn(), nowTs: () => 1,
    ApiErr: class extends Error {}, noReply: () => false, lost: new Set(), closed: true, askReplies: vi.fn(), ...context };
  runInNewContext(code, all);
  return all as { action: (...a: unknown[]) => unknown; askReplies: ReturnType<typeof vi.fn> };
}
const answer = (ok: boolean) => vi.fn(async () => { if (!ok) throw new Error('refused'); return { id: 5, state: 'sent', status: 'live' }; });
const settle = () => new Promise((r) => setTimeout(r));

it.each([true, false])('a new post (taken: %s)', async (ok) => {
  const s = sender('./Write.svelte', '  function send(m: Message)', '  // my live post', 'send', {
    sent: false, edit: null, d: null, build: false, read: null, topic: null, prefix: '', overlay: { id: 1 }, close: vi.fn(), stand: () => ({ id: -1 }), land: vi.fn(), burst: vi.fn(),
    unsent: {}, api: { newChannelPost: answer(ok) } });
  s.action({ body: 'x', anon: false, photos: [], poll: null });
  await settle();
  expect(s.askReplies.mock.calls).toEqual(ok ? [['post']] : []);
});

it('a held comment does not ask', async () => {
  const s = sender('./Thread.svelte', '  async function deliver(', '  // only one out in the group', 'deliver', {
    id: 1, mask: false, road: null, going: 1, missed: false, sending: [], threads: {}, draft: { add: vi.fn() }, addressed: new Map(),
    api: { newChannelComment: vi.fn(async () => ({ id: 5, state: 'held' })) } });
  await s.action({ id: -1 }, { body: 'x', anon: false, photos: [], private: false }, null);
  expect(s.askReplies).not.toHaveBeenCalled();
});

it.each([[true, false], [false, false], [true, true]])('a comment (taken: %s, private: %s)', async (ok, secret) => {
  const s = sender('./Thread.svelte', '  async function deliver(', '  // only one out in the group', 'deliver', {
    id: 1, mask: false, road: null, going: 1, missed: false, sending: [], threads: {}, draft: { add: vi.fn() }, addressed: new Map(),
    api: { newChannelComment: answer(ok), newPrivateChannelAnswer: answer(ok) } });
  await s.action({ id: -1 }, { body: 'x', anon: false, photos: [], private: secret }, null);
  expect(s.askReplies.mock.calls).toEqual(ok && !secret ? [['comment']] : []);
});

it.each([true, false])("the author's own reply (taken: %s)", async (ok) => {
  const s = sender('./ChannelReply.svelte', '  async function send()', '  async function drop(', 'send', {
    ready: true, body: 'x', link: '', photos: [], pid: 1, sending: false, mine: [], why: null, reason: () => '', clearPhoto: vi.fn(), learn: vi.fn(),
    api: { newChannelReply: answer(ok) } });
  await s.action();
  expect(s.askReplies.mock.calls).toEqual(ok ? [['comment']] : []);
});
