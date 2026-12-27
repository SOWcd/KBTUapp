import { describe, expect, it } from 'vitest';
import type { EventCard, Org } from './api';
import { byWeight, clubSub, nextLines, soonByOrg } from './clubs';
import { clubHit as hit } from './search';
import { tn } from './i18n/index.svelte';

const org = (id: number, name: string, members: number, subscribers: number, gov = false) => ({ id, name, members, subscribers, abbr: null, ...(gov ? { gov } : {}) }) as unknown as Org;

describe('the Clubs tab order', () => {
  it('puts the Student Government first, then members, then followers, empty clubs last', () => {
    const l = [org(1, 'Empty', 0, 0), org(2, 'Followed', 0, 9), org(3, 'Big', 30, 1), org(4, 'Gov', 2, 0, true), org(5, 'Mid', 30, 4)];
    expect(l.sort(byWeight).map((o) => o.name)).toEqual(['Gov', 'Mid', 'Big', 'Followed', 'Empty']);
  });
  it('finds by name or short name', () => {
    const o = { ...org(1, 'Open Mic', 1, 1), abbr: 'OM' } as Org;
    expect([hit(o, 'mic'), hit(o, ' om '), hit(o, 'chess')]).toEqual([true, true, false]);
  });
  it('finds by any language, any case, yo as ye, word starts only', () => {
    // shown in English, typed in Russian: "\u0401\u043b\u043a\u0430 \u041a\u043b\u0443\u0431"
    const o = { ...org(1, 'Tree Club', 1, 1), orig: { name: '\u0401\u043b\u043a\u0430 \u041a\u043b\u0443\u0431' } } as Org;
    expect([hit(o, '\u0435\u043b\u043a\u0430'), hit(o, '\u041a\u041b\u0423\u0411'), hit(o, 'tree'), hit(o, 'b')]).toEqual([true, true, true, false]);
  });
});

it('only shows events that are still upcoming, even with a cached past preview', () => {
  const past = { id: 1, title: 'November Workshop', startsAt: 1000 };
  const o = { ...org(1, 'Example Club', 6, 0), last: past };
  const event = (id: number, title: string, startsAt: number, status: EventCard['status'] = 'published') =>
    ({ id, org: o, title, startsAt, status }) as unknown as EventCard;
  const next = event(2, 'Next Workshop', 3000);
  const later = event(3, 'Later Workshop', 4000);
  const events = [event(past.id, past.title, past.startsAt), later, event(4, 'Cancelled', 2400, 'cancelled'), next,
    event(5, 'Draft', 2500, 'draft')];

  expect(clubSub(o, nextLines(soonByOrg(events, 2000)))).toContain(next.title);
  expect(clubSub(o, nextLines(soonByOrg(events, next.startsAt)))).toContain(later.title);
  expect(clubSub(o, nextLines(soonByOrg(events, later.startsAt)))).toBe(tn('club.members', o.members));
});
