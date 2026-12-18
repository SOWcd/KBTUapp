import { expect, it, vi } from 'vitest';
vi.mock('./state/data.svelte', () => ({ data: { orgs: [] } }));
import { ARCHIVE_LOOKS, CLUB_LOOKS, SCHOOL_LOOKS, type Skin } from './awards';
import { ticketColor } from './ticketColor';
import { luminance, qrInk } from './color';

it('uses the event tint only when the ticket has no lanyard colour', () => {
  expect(ticketColor('#18aa99', null)).toBe('#18aa99');
  expect(ticketColor('#18aa99', 'cheer')).toBe('#181a34');
  expect(ticketColor('#18aa99', 'knights')).toBe('#143270');
  expect(ticketColor('#18aa99', 'moments')).toBe('#3a2116');
  expect(ticketColor('#18aa99', 'faces')).toBe('#160c22');
  expect(ticketColor('#18aa99', 'studex')).toBe('#10275a');
});

it('matches every club and school ticket, including pale lanyards', () => {
  for (const [skin, look] of Object.entries({ ...CLUB_LOOKS, ...SCHOOL_LOOKS, ...ARCHIVE_LOOKS })) {
    const base = ticketColor('#18aa99', skin as Skin);
    expect(base).toBe(look.bg[1]);
    expect(1.05 / (luminance(qrInk(base)) + 0.05)).toBeGreaterThanOrEqual(7);
  }
});
