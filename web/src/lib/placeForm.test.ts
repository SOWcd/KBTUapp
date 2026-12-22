import { expect, it, vi } from 'vitest';
import { badGisOf, placeBody, placeError, placeKindOf, splitGis, type PlaceForm } from './placeForm';

vi.mock('./i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('./i18n/staff', () => ({ sw: (key: string) => key }));
const form = (patch: Partial<PlaceForm> = {}): PlaceForm => ({ place: '', placeUrl: '', online: false, onlineUrl: '', tba: false, ...patch });
const gis = 'https://2gis.kz/almaty/geo/123';

it.each([['Room 305', 'room'], ['Atrium', 'room'], ['Building 2', 'bldg2'], ['Dormitory', 'dorm'], ['Example venue', 'elsewhere']] as const)(
  'recognizes %s and rejects a conflicting editor choice', (place, kind) => {
    expect(placeKindOf(form({ place }))).toBe(kind);
    expect(placeError(form({ place }), kind)).toBe('');
    expect(placeError(form({ place }), kind === 'room' ? 'elsewhere' : 'room')).not.toBe('');
  });

it('requires a place, accepts a link alone, and enforces text and link length limits', () => {
  expect(placeError(form(), null)).toBe('ed.need');
  expect(placeError(form({ placeUrl: gis }), 'elsewhere')).toBe('');
  expect(placeBody(form({ placeUrl: gis })).place).toBe('2GIS');
  expect(placeError(form({ place: 'x'.repeat(80) }), 'elsewhere')).toBe('');
  expect(placeError(form({ place: 'x'.repeat(81) }), 'elsewhere')).toBe('ed.placeTooLong');
  expect(badGisOf(form({ placeUrl: gis + 'x'.repeat(500 - gis.length) }))).toBe(false);
  expect(badGisOf(form({ placeUrl: gis + 'x'.repeat(501 - gis.length) }))).toBe(true);
});

it.each(['http://2gis.kz/path', 'https://2gis.kz.example.org/path', 'https://example.org/2gis.kz/path'])(
  'rejects a non-2GIS URL %s', (placeUrl) => {
    expect(placeError(form({ place: 'Example venue', placeUrl }), null)).toBe('ed.placeLinkBad');
  });

it('splits a pasted share and removes an irrelevant map URL from a campus side', () => {
  const elsewhere = form({ place: `Example venue, ${gis}` });
  expect(splitGis(elsewhere)).toBe(true);
  expect(elsewhere).toMatchObject({ place: 'Example venue', placeUrl: gis });
  const campus = form({ place: `TB 3 ${gis}`, placeUrl: gis });
  expect(splitGis(campus)).toBe(false);
  expect(campus).toMatchObject({ place: 'TB 3', placeUrl: '' });
});

it('drops stale physical fields for online or undecided events', () => {
  const original = form({ place: 'Old hall', placeUrl: gis, onlineUrl: ' https://meet.example.org/room ' });
  expect(placeBody({ ...original, online: true })).toEqual({ place: '', placeUrl: null, online: true, onlineUrl: 'https://meet.example.org/room' });
  expect(placeBody({ ...original, tba: true })).toEqual({ place: '', placeUrl: null, online: false, onlineUrl: null });
  expect(placeBody(original)).toEqual({ place: 'Old hall', placeUrl: gis, online: false, onlineUrl: null });
  expect(placeError(form({ tba: true, placeUrl: 'invalid' }), null)).toBe('');
});

it.each(['', ' https://meet.example.org/room '])('allows an online event with optional meeting link %s', (onlineUrl) => {
  expect(placeError(form({ online: true, onlineUrl }), null)).toBe('');
});

it.each(['http://meet.example.org', 'https://t.me/example', 'https://user:pass@meet.example.org', 'javascript:alert(1)'])(
  'rejects an invalid meeting link %s', (onlineUrl) => {
    expect(placeError(form({ online: true, onlineUrl }), null)).toBe('ed.onlineBad');
  });
