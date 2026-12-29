import { expect, it } from 'vitest';
import type { EventCard, Post } from './api';
import { feedPlaces, feedSlides } from './feedMix';

const NOW = 2_000_000_000, DAY = 86400;
const ev = (id: number) => ({ id }) as unknown as EventCard;
const events = (n: number) => Array.from({ length: n }, (_, i) => ev(i + 1));
const post = (id: number, days: number, more: Partial<Post> = {}) => ({ id, body: '', photo: { w: 1, h: 1 }, createdAt: NOW - days * DAY, ...more }) as unknown as Post;
const video = (id: number, days: number) => post(id, days, { body: `Backstage\n\nhttps://www.tiktok.com/@club/video/74123456789012345${id}` });
const keys = (es: EventCard[], ps: Post[], now = ps, from = 0) => feedSlides(es, now, feedPlaces(es, ps, NOW, from)).map((s) => s.key).join(' ');

it('events lead, a post after every three, a video and a picture in turn', () => {
  expect(keys(events(7), [post(50, 1), video(60, 2), video(61, 200)])).toBe('e1 e2 e3 p60 e4 e5 e6 p50 e7 p61');
  expect(keys(events(1), [video(60, 200)])).toBe('e1 p60'); // a quiet week: they follow the last event
});

it('no posts: the events alone, as they were', () => {
  expect(keys(events(5), [])).toBe('e1 e2 e3 e4 e5');
  expect(feedSlides(events(2), [], null).map((s) => s.key)).toEqual(['e1', 'e2']);
});

it('only what a slide can show, and no more than twenty', () => {
  const tg = { url: 'https://t.me/club/1', views: null, reactions: [] };
  expect(keys(events(1), [post(50, 40), post(51, 1, { photo: null }), post(52, 1, { tg: { ...tg, media: 'video' } }),
    post(53, 1, { casting: { from: 0, to: 0, place: '', cancelled: false } }), post(54, 1, { tg: { ...tg, media: null } })])).toBe('e1 p54');
  expect(feedPlaces(events(1), Array.from({ length: 90 }, (_, i) => video(10 + i, i)), NOW).posts).toHaveLength(20);
});

it('a hidden post leaves, and nothing else moves', () => {
  const all = [video(60, 1), video(61, 2)];
  expect(keys(events(7), all, [all[1]])).toBe('e1 e2 e3 e4 e5 e6 p61 e7');
  // an event gone or new while the Feed is open: the posts keep their places between the others
  const places = feedPlaces(events(7), all, NOW);
  expect(feedSlides([ev(9), ...events(7).slice(1)], all, places).map((s) => s.key).join(' ')).toBe('e9 e2 e3 p60 e4 e5 e6 p61 e7');
});

it('posts that land after the Feed opened stand ahead of the reader', () => {
  expect(keys(events(7), [video(60, 1)], undefined, 5)).toBe('e1 e2 e3 e4 e5 p60 e6 e7');
});
