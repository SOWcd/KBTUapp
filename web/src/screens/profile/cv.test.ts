import { expect, it, vi } from 'vitest';

// a school as the server sends it (clubs.py seeds i18n.ru.abbr) and api/client.ts leaves it in English
const SITE_RU = '\u0428\u0418\u0422\u0438\u0418'; // how the portal writes SITE for most students
vi.mock('../../lib/state/data.svelte', () => ({ data: { orgs: [
  { id: 1, kind: 'school', slug: 'site', name: 'School of Information Technology and Engineering', abbr: 'SITE', orig: { name: 'Shkola IT' },
    i18n: { ru: { abbr: '\u0428\u0418\u0422\u0438\u0418' }, en: { name: 'School of Information Technology and Engineering', abbr: 'SITE' } } },
  { id: 2, kind: 'school', slug: 'ise', name: 'International School of Economics', abbr: 'ISE' },
] } }));
import { careerSchools, studySince } from './cv';

const tracks = ['site-games', 'site-robotics', 'ise-economics', 'ise-uol-data', 'bs-finance'];

it('opens the career picker on the school the profile already has, whatever language the portal wrote it in', () => {
  expect(careerSchools(tracks, [], SITE_RU).find((school) => school.home)?.programmes).toEqual(['site-robotics', 'site-games']);
  // ISE carries its University of London programmes
  expect(careerSchools(tracks, ['ise-uol-data'], 'ISE').find((school) => school.home)).toMatchObject({
    id: 'ise', programmes: ['ise-economics', 'ise-uol-data'], picked: ['ise-uol-data'],
  });
  // an unknown or missing school: no home, the picker asks for the school
  expect(careerSchools(tracks, [], 'Some other school').some((school) => school.home)).toBe(false);
  expect(careerSchools(tracks, [], null).some((school) => school.home)).toBe(false);
});

it("prefills the CV's KBTU period from the profile's year", () => {
  expect(studySince(2, new Date(2026, 11, 8))).toBe('2025-09');
  expect(studySince(1, new Date(2026, 8, 1))).toBe('2026-09');
  expect(studySince(1, new Date(2027, 4, 1))).toBe('2026-09');
  expect(studySince(null)).toBeUndefined();
});
