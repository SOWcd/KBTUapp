import { test } from 'vitest';
import assert from 'node:assert/strict';
import { Demo } from './demo';
import type { ChannelFeedPage, EventFull, Me, Org, Round, CommentThread } from './types';

const me = { id: 40, demo: true, settings: { lang: 'en', theme: 'dark' } } as Me;
const event = { id: 2, title: 'Demo event', price: 5000, my: null, saved: false } as EventFull;
const org = { id: 3, name: 'Demo club', myRequest: null, subscribed: false,
  round: { id: 8, closesAt: 2000000000, applied: false, quick: true } } as Org;
const read = async <T>(path: string): Promise<T> => {
  assert.ok(['/events/2', '/orgs/3', '/posts?scope=all'].includes(path), `unexpected read ${path}`);
  return structuredClone(path.startsWith('/events') ? event : org) as T;
};
const noRead = async <T>(): Promise<T> => { throw new Error('This action must not read the server'); };

test('going, saved and cancellation stay local and never expose a real QR', async () => {
  const demo = new Demo(me);
  const going = await demo.call('POST', '/events/2/registration', {}, read) as EventFull;
  assert.equal(going.my?.status, 'going');
  assert.equal(going.my?.ticketCode, 'DEMO:2');
  assert.equal(going.price, null);
  assert.equal(event.my, null);
  await demo.call('PUT', '/events/2/saved', undefined, noRead);
  const refreshed = demo.decorate('/events', [event]) as EventFull[];
  assert.equal(refreshed[0].my?.ticketCode, 'DEMO:2');
  assert.equal(refreshed[0].saved, true);
  const cancelled = await demo.call('DELETE', '/events/2/registration', {}, read) as EventFull;
  assert.equal(cancelled.my?.status, 'cancelled');
  const seeded = demo.decorate('/events/9', { ...event, id: 9, my: { ticketCode: 'ABCD', status: 'going' } }) as EventFull;
  assert.equal(seeded.my?.ticketCode, 'DEMO:9');
  assert.equal((new Demo(me).decorate('/events/2', event) as EventFull).my, null);
});

test('ordinary club applications and follows survive catalogue refresh only in this tab', async () => {
  const demo = new Demo(me);
  assert.equal((await demo.call('POST', '/orgs/3/join-requests', {}, read) as Org).myRequest, 'pending');
  await demo.call('PUT', '/orgs/3/subscription', undefined, read);
  const refreshed = demo.decorate('/orgs', [org]) as Org[];
  assert.equal(refreshed[0].myRequest, 'pending');
  assert.equal(refreshed[0].subscribed, true);
  assert.equal(org.myRequest, null);
  assert.equal((await demo.call('DELETE', '/orgs/3/join-requests/mine', {}, read) as Org).myRequest, null);
});

test('one-tap round applications need no earlier round read and survive refresh', async () => {
  const demo = new Demo(me);
  demo.decorate('/orgs', [org]);
  const applied = await demo.call('POST', '/rounds/8/apply', { answers: {}, departments: [] }, noRead) as Round;
  assert.equal(applied.mine?.stage, 'sent');
  assert.equal((demo.decorate('/orgs/3', org) as Org).round?.applied, true);
  assert.equal((await demo.call('GET', '/orgs/3/round', undefined, read) as Round).mine?.stage, 'sent');
  await demo.call('DELETE', '/rounds/8/apply', undefined, noRead);
  assert.equal((demo.decorate('/orgs/3', org) as Org).round?.applied, false);
});

test('feed posts, reactions, edits and comments cannot invoke a server read or write', async () => {
  const demo = new Demo(me);
  const post = await demo.call('POST', '/forum-posts', { body: 'Demo post', anon: false }, noRead) as { id: number };
  const id = post.id;
  assert.deepEqual(await demo.call('PUT', `/forum-posts/${id}/heart`, { hearted: true }, noRead), { hearted: true, hearts: 1 });
  await demo.call('POST', `/forum-posts/${id}/thread`, { body: 'Demo reply' }, noRead);
  await demo.call('POST', `/forum-posts/${id}/edit`, { body: 'Changed demo post' }, noRead);
  const feed = await demo.call('GET', '/forum-posts/feed/page?order=new', undefined, noRead) as ChannelFeedPage;
  assert.equal(feed.posts[0].body, 'Changed demo post');
  assert.equal(feed.posts[0].comments, 1);
  assert.equal(feed.posts[0].msg, null); // never invent a real Telegram message ID
  assert.equal(feed.posts[0].hearted, true);
  feed.posts[0].body = 'caller cannot mutate private state';
  assert.equal((await demo.call('GET', '/forum-posts/feed/page', undefined, noRead) as ChannelFeedPage).posts[0].body, 'Changed demo post');
  assert.deepEqual(await new Demo(me).call('GET', '/forum-posts/feed/page', undefined, noRead), { posts: [], cursor: null });
  await demo.call('DELETE', `/forum-posts/${id}`, undefined, noRead);
  assert.deepEqual(await demo.call('GET', '/forum-posts/feed/page', undefined, noRead), { posts: [], cursor: null });
});

test('comments and reports are private and unknown routes fail closed', async () => {
  const demo = new Demo(me);
  const thread = await demo.call('POST', '/events/2/comments', { body: 'Demo comment' }, noRead) as CommentThread;
  assert.equal(thread.items[0].body, 'Demo comment');
  await demo.call('POST', '/reports', { target: 'event', id: 2 }, noRead);
  for (const [method, path] of [['GET', '/users/1'], ['POST', '/events/2/checkin'], ['POST', '/admin/broadcast'], ['POST', '/new-feature']]) {
    await assert.rejects(demo.call(method, path, {}, noRead), { message: 'demo' });
  }
});
