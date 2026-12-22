import { describe, expect, it, vi } from 'vitest';
import { at, countdown, dateInput, dayNo, fromInputs, parts, time } from './time';

vi.mock('./i18n/index.svelte', () => ({ i18n: { lang: 'en' }, t: (key: string) => key }));

describe('Kazakhstan date inputs', () => {
  it.each([
    ['2026-01-01', '00:00', '2025-12-31T19:00:00Z'],
    ['2028-02-29', '23:59', '2028-02-29T18:59:00Z'],
    ['2026-07-01', '12:30', '2026-07-01T07:30:00Z'],
  ])('round trips %s %s with a fixed UTC+5 offset', (date, hm, utc) => {
    const ts = fromInputs(date, hm);
    expect(ts).toBe(Date.parse(utc) / 1000);
    expect(dateInput(ts)).toBe(date);
    expect(time(ts)).toBe(hm);
  });

  it.each([
    ['', '12:00'], ['2026-1-01', '12:00'], ['2026-01-01', '1:00'],
    ['2026-01-01', '12:00:00'], ['2026-01-01 ', '12:00'],
    ['2026-02-29', '12:00'], ['2100-02-29', '12:00'], ['2026-04-31', '12:00'],
    ['2026-00-01', '12:00'], ['2026-13-01', '12:00'], ['2026-01-00', '12:00'],
    ['2026-01-32', '12:00'], ['2026-01-01', '24:00'], ['2026-01-01', '12:60'],
  ])('rejects invalid input %s %s instead of moving the event', (date, hm) => {
    expect(fromInputs(date, hm)).toBeNaN();
  });

  it('changes the local day at 19:00 UTC, including the year boundary', () => {
    const midnight = Date.parse('2025-12-31T19:00:00Z') / 1000;
    expect(dayNo(midnight) - dayNo(midnight - 1)).toBe(1);
    expect(dateInput(midnight - 1)).toBe('2025-12-31');
    expect(parts(midnight)).toEqual({ y: 2026, m: 0, d: 1, wd: 4, h: 0, min: 0 });
    expect(at(2026, 0, 1)).toBe(midnight);
  });

  it('floors countdown seconds, clamps expired timers and keeps hours beyond a day', () => {
    expect(countdown(-1)).toBe('00:00:00');
    expect(countdown(59.9)).toBe('00:00:59');
    expect(countdown(3600)).toBe('01:00:00');
    expect(countdown(90061)).toBe('25:01:01');
  });
});
