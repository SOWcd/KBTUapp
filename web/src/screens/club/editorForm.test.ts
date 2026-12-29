import { expect, it, vi } from 'vitest';
import { blankForm, formErrors, type EventForm } from './editorForm';
import ru from '../../lib/i18n/staff.ru';
import kk from '../../lib/i18n/staff.kk';
import en from '../../lib/i18n/staff.en';

vi.mock('../../lib/i18n/index.svelte', () => ({ t: (key: string) => key }));
vi.mock('../../lib/i18n/staff', () => ({ sw: (key: string) => key }));
vi.mock('./eventMedia.svelte', () => ({ BRAND: '#000000', COLORS: ['#000000'] }));

const form = (patch: Partial<EventForm> = {}): EventForm => ({ ...blankForm('Test Recipient'), title: 'Test event', tba: true,
  cap: 'limited', seats: '1', paid: true, price: '1', payPhone: '+7 707 123 45 67', ...patch });
const context = (): Parameters<typeof formErrors>[1] => {
  const now = Math.floor(Date.now() / 1000);
  return { startTs: now + 86400, endTs: null, regTs: now + 3600, live: false, placeChoice: null,
    canPrice: true, isMeeting: false, capSeats: null, teamsOk: true, regMode: 'date', santaDrawn: false };
};

it.each([
  ['price', '0', 'ed.priceRange'], ['price', '1000001', 'ed.priceRange'], ['price', '1.5', 'ed.priceRange'],
  ['payTo', 'A', 'ed.payToShort'], ['payPhone', '+7 707 123 45', 'ed.phoneBad'],
  ['freeFirst', '-1', 'ed.freeFirstRange'], ['freeFirst', '5001', 'ed.freeFirstRange'],
  ['seats', '0', 'ed.seatsRange'], ['seats', '1.5', 'ed.seatsRange'],
] as const)('explains the invalid %s value %s', (field, value, key) => {
  expect(formErrors(form({ [field]: value }), context())[field]).toBe(key);
});

it('accepts the existing valid boundaries and optional free-ticket count', () => {
  for (const price of ['1', '1000000']) for (const freeFirst of ['', '0', '5000']) {
    expect(Object.values(formErrors(form({ price, freeFirst }), context())).filter(Boolean)).toEqual([]);
  }
});

it('stops the questions the server would refuse', () => {
  const q = (label: string, opts?: string) => ({ label, kind: opts === undefined ? 'text' as const : 'choice' as const, opts: opts ?? '', required: false });
  const bad = (...list: ReturnType<typeof q>[]) => formErrors(form({ form: list }), context()).form;
  expect(bad(q('Size', '1,2,3,4,5,6,7,8'), q('Team'))).toBe('');
  expect(bad(q('Size', '1,2,3,4,5,6,7,8,9'))).toBe('ed.formBad');
  expect(bad(q('Size', `S,${'x'.repeat(41)}`))).toBe('ed.formBad');
  expect(bad(q('Your  team'), q('your team '))).toBe('ed.formBad');
});

it('explains missing, past and too-late registration deadlines', () => {
  const x = context();
  expect(formErrors(form(), { ...x, regTs: NaN }).reg).toBe('ed.regInvalid');
  expect(formErrors(form(), { ...x, regTs: x.startTs + 1 }).reg).toBe('ed.regLate');
  expect(formErrors(form(), { ...x, regTs: 0 }).reg).toBe('ed.past');
});

it('provides the error hints in all three organizer dictionaries', () => {
  for (const words of [ru, kk, en]) for (const key of ['ed.priceRange', 'ed.payToShort', 'ed.freeFirstRange', 'ed.seatsRange', 'ed.regInvalid', 'ed.phoneBad'] as const) {
    expect(words[key].trim().length).toBeGreaterThan(0);
  }
});


it('allows a title correction when the viewer cannot read or edit payment details', () => {
  const hidden = form({ payTo: '', payPhone: '', price: '2000', title: 'Corrected title' });
  const errors = formErrors(hidden, { ...context(), canPrice: false });
  expect(Object.values(errors).filter(Boolean)).toEqual([]);
  expect(formErrors(hidden, context()).payPhone).toBe('ed.phoneBad');
  expect(formErrors(hidden, context()).payTo).toBe('ed.payToShort');
});
