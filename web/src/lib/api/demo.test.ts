import { test } from 'vitest';
import assert from 'node:assert/strict';
import { Demo } from './demo';
import { FIRST, world } from './demoWorld';
import type { ChannelComment, ChannelFeedPage, ChannelPoll, ChannelReactions, CommentThread, EventFull, Friends, Me, Org, PersonCard, Post, Round } from './types';

const me = { id: 40, demo: true, settings: { lang: 'en', theme: 'dark' }, donate: '+7', library: { consent: true }, student: null, off: ['map'] } as unknown as Me;
const open = () => { const d = new Demo(me); return { d, get: <T>(path: string) => d.call('GET', path, undefined) as Promise<T>, send: <T>(m: string, path: string, body?: unknown) => d.call(m, path, body) as Promise<T> }; };
const [game, robots] = [FIRST + 1, FIRST + 2];

test('the reviewer is a made-up student, whatever the server says of the account', () => {
  const { d } = open();
  const mine = d.decorate('/me?platform=ios', me) as Me;
  assert.equal(mine.student?.ms, true);
  assert.equal(mine.name, 'Demo S.');
  assert.deepEqual([mine.donate, mine.library, mine.memberships], [undefined, undefined, []]);
  assert.ok(mine.off?.includes('map') && mine.off.includes('penpal'));
  const map = { nodes: [] };
  assert.equal(d.decorate('/map/graph?map=kbtu', map), map);
});

test('tickets: two at the start, going, saved and cancelled in this tab alone, never a real code', async () => {
  const { get, send } = open();
  const events = await get<EventFull[]>('/events');
  assert.equal(events.filter((e) => e.my?.status === 'going').length, 2);
  for (const e of events) if (e.my) assert.equal(e.my.ticketCode, `DEMO:${e.id}`);
  assert.equal((await send<EventFull>('POST', `/events/${FIRST + 4}/registration`, {})).my?.ticketCode, `DEMO:${FIRST + 4}`);
  await send('PUT', `/events/${FIRST + 4}/saved`);
  assert.equal((await get<EventFull>(`/events/${FIRST + 4}`)).saved, true);
  assert.equal((await send<EventFull>('DELETE', `/events/${game}/registration`)).my?.status, 'cancelled');
  assert.equal((await open().get<EventFull>(`/events/${game}`)).my?.status, 'going');
  assert.ok((await get<EventFull[]>('/events/past'))[0].my?.checkedInAt);
  assert.ok((await get<EventFull[]>(`/orgs/${FIRST + 1}/events`)).every((e) => e.org.id === FIRST + 1));
});

test('clubs: follow, apply, a one-tap round', async () => {
  const { get, send } = open();
  assert.equal((await send<Org>('POST', `/orgs/${FIRST + 3}/join-requests`, {})).myRequest, 'pending');
  assert.equal((await send<Org>('PUT', `/orgs/${robots}/subscription`)).subscribed, true);
  const round = (await get<Round>(`/orgs/${robots}/round`)).id;
  assert.equal((await send<Round>('POST', `/rounds/${round}/apply`, { answers: {}, departments: [] })).mine?.stage, 'sent');
  assert.equal((await get<Org[]>('/orgs'))[1].round?.applied, true);
  await send('DELETE', `/rounds/${round}/apply`);
  assert.equal((await get<Org>(`/orgs/${robots}`)).round?.applied, false);
  assert.equal((await send<Post>('PUT', `/posts/${FIRST + 1}/reactions/fire`)).reactions.fire, 6);
});

test('friends: a request answered, one sent, one ended', async () => {
  const { d, get, send } = open();
  const names = async () => { const f = await get<Friends>('/friends'); return [f.friends.length, f.incoming.length, f.outgoing.length]; };
  assert.deepEqual(await names(), [3, 1, 0]);
  await send('POST', `/friends/requests/${FIRST + 4}/accept`);
  assert.equal((await send<{ friendship: string }>('POST', '/friends/requests', { userId: FIRST + 5 })).friendship, 'requested');
  await send('DELETE', `/friends/${FIRST + 1}`);
  assert.deepEqual(await names(), [3, 0, 1]);
  assert.equal((d.decorate('/me', me) as Me).counters.friendRequests, 0);
  assert.equal((await get<PersonCard>(`/users/${FIRST + 2}`)).going[0].id, robots);
  assert.equal((await get<PersonCard>('/users/40')).name, 'Demo S.');
});

test('the Forum: made-up people, my post, a reaction, a vote and a comment', async () => {
  const { get, send } = open();
  const feed = () => get<ChannelFeedPage>('/forum-posts/feed/page?order=new').then((f) => f.posts);
  assert.equal((await feed()).length, 4);
  assert.ok((await feed()).some((p) => p.anon && !p.person));
  const { id } = await send<{ id: number }>('POST', '/forum-posts', { body: 'Demo post', anon: false });
  await send('POST', `/forum-posts/${id}/thread`, { body: 'Demo reply' });
  await send('POST', `/forum-posts/${id}/edit`, { body: 'Changed demo post' });
  const mine = (await feed())[0];
  assert.deepEqual([mine.body, mine.comments], ['Changed demo post', 1]);
  mine.body = 'caller cannot mutate private state';
  assert.equal((await feed())[0].body, 'Changed demo post');
  const liked = await send<ChannelReactions>('PUT', `/forum-posts/${FIRST + 1}/react`, { emoji: '\u{1F525}' });
  assert.deepEqual([liked.picks, liked.hearts], [[{ emoji: '\u{1F525}', n: 7 }], 7]);
  assert.equal((await send<ChannelReactions>('PUT', `/forum-posts/${FIRST + 1}/react`, { emoji: null })).hearts, 6);
  assert.deepEqual((await send<ChannelPoll>('PUT', `/forum-posts/${FIRST + 3}/vote`, { choice: 1 })).counts, [18, 15, 9]);
  await send('DELETE', `/forum-posts/${id}`);
  assert.equal((await feed()).length, 4);
});

test('a blocked person: friend no more, their signed words gone, an anonymous one stays', async () => {
  const { get, send } = open();
  const seen = async () => [(await get<ChannelFeedPage>('/forum-posts/feed/page')).posts.map((p) => p.id - FIRST), (await get<ChannelComment[]>(`/forum-posts/${FIRST + 2}/thread`)).length];
  await send('POST', '/blocks', { user: FIRST + 1 });
  assert.deepEqual(await seen(), [[2, 3, 4], 1]);
  assert.equal((await get<PersonCard>(`/users/${FIRST + 1}`)).blocked, true);
  assert.equal((await get<Friends>('/friends')).friends.length, 2);
  await send('POST', '/blocks', { user: FIRST + 1, on: false });
  assert.deepEqual(await seen(), [[1, 2, 3, 4], 2]);
  await send('POST', `/forum-replies/${FIRST + 1}/report`);
  await send('POST', '/reports', { target: 'fpost', id: FIRST + 1 });
});

test('a rating, an invitation, a nick and a new club', async () => {
  const { d, get, send } = open(), past = `/events/${FIRST + 5}`;
  await send('PUT', `${past}/rating/dismiss`);
  assert.equal((await get<EventFull[]>('/events/past'))[0].my?.ratingDismissed, true);
  assert.equal((await send<EventFull>('PUT', `${past}/rating`, { score: 5 })).my?.rating, 5);
  const states = (l: { state: string }[]) => l.map((x) => x.state);
  assert.deepEqual(states(await get(`/events/${game}/invites`)), ['going', 'none', 'going']);
  assert.deepEqual(states(await send('POST', `/events/${game}/invites`, { userId: FIRST + 2 })), ['going', 'invited', 'going']);
  await send('PATCH', '/me', { nick: 'Tester' });
  assert.equal((d.decorate('/me', me) as Me).name, 'Tester');
  await send('POST', '/club-applications', { name: 'Chess at noon' });
  assert.equal((await get<{ application: { status: string } }>('/club-applications/mine')).application.status, 'pending');
  await assert.rejects(d.call('GET', '/friends/find?username=x', undefined), { code: 'not_found' });
});

test('what the profile editors save stays, through a fresh /me too', async () => {
  const { d, send } = open();
  await send('PATCH', '/me', { skin: null, frame: 'snow' });
  await send('PATCH', '/me', { city: 'Almaty' });
  await send('PATCH', '/me', { cityHidden: true });
  await send('PATCH', '/me', { phone: '+77070000000', birthDate: '2005-05-05', birthdayNotify: true });
  const mine = () => d.decorate('/me', me) as Me;
  assert.deepEqual([mine().frame, mine().city, mine().student?.phone, mine().birthDate, mine().birthdayNotify], ['snow', { name: 'Almaty', hidden: true }, '+77070000000', '2005-05-05', true]);
  await send('PATCH', '/me', { city: null, phone: null, birthDate: null });
  assert.deepEqual([mine().city, mine().student?.phone, mine().birthdayNotify], [null, null, false]);
  await send('DELETE', '/me/photo');
  assert.equal((await send<Me>('PATCH', '/me', { avatarTg: true })).photo.telegram, true);
});

test('a new poll counts from nothing; a study, a chat, the anthem and the invite QR answer', async () => {
  const { d, get, send } = open();
  const { id } = await send<{ id: number }>('POST', '/forum-posts', { body: 'Tea?', anon: true, poll: { options: ['Yes', 'No'], days: 1 } });
  const poll = await send<ChannelPoll>('PUT', `/forum-posts/${id}/vote`, { choice: 0 });
  assert.deepEqual([poll.total, poll.counts], [1, [1, 0]]);
  await send('POST', '/research/requests', { title: 'x' });
  await assert.rejects(d.call('POST', '/research/import', { url: 'x' }), { code: 'not_found' });
  assert.equal((await send<{ status: string }>('POST', '/chats/suggest', { link: '@kbtu_chat' })).status, 'sent');
  assert.equal((await send<{ unlocked: { code: string }[] }>('POST', '/me/anthem')).unlocked[0].code, 'anthem');
  assert.equal((await get<{ usedBy: unknown }>('/friends/joined?since=0')).usedBy, null);
});

test('the account can be deleted and kept', async () => {
  const { send } = open();
  assert.ok((await send<Me>('POST', '/me/delete', {})).deleteAt);
  assert.equal((await send<Me>('POST', '/me/keep')).deleteAt, null);
});

test('comments stay here and unknown routes fail closed', async () => {
  const { d, send } = open();
  assert.equal((await send<CommentThread>('POST', `/events/${game}/comments`, { body: 'Demo comment' })).items[0].body, 'Demo comment');
  for (const [method, path] of [['POST', `/events/${game}/checkin`], ['POST', '/admin/broadcast'], ['GET', '/admin/inbox'], ['POST', '/new-feature']])
    await assert.rejects(d.call(method, path, {}), { message: 'demo' });
  await assert.rejects(d.call('GET', '/users/1', undefined)); // a real id is nobody here
});

test('no id of the world can be a real row', () => {
  const w = world(1_800_000_000);
  for (const x of [...w.people, ...w.orgs, ...w.events, ...w.past, ...w.posts, ...w.forum, ...[...w.threads.values()].flat()]) assert.ok(x.id >= FIRST);
});
