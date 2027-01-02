import { expect, test, vi } from 'vitest';
import { at, dayRange, daySpan, endTime, fromInputs, multiDay, nowTs } from './time';
import { serverDate } from './clock';
import { MASTER, ONLINE, span, TERMS } from './academic';
import { i18n, LANGS } from './i18n/index.svelte';

test('academic dates keep their exact text in every language and reuse date formatters', () => {
  const previous = i18n.lang, NativeFormat = Intl.DateTimeFormat;
  const ranges = [...TERMS, ...MASTER].flatMap((term) => term.rows.map(span));
  for (const at of ONLINE) { const [a, b = a] = at.split('/'); ranges.push([a, b]); }
  const locales = { ru: 'ru-RU', kk: 'kk-KZ', en: 'en-GB' } as const;
  const construct = vi.spyOn(Intl, 'DateTimeFormat');
  try {
    // Opening, revealing past rows and reopening must not build a formatter for each row.
    for (const lang of LANGS) {
      i18n.lang = lang;
      for (const month of ['long', 'short'] as const) dayRange(...ranges[0], month);
    }
    const warmed = construct.mock.calls.length;
    for (let visit = 0; visit < 2; visit++) for (const lang of LANGS) {
      i18n.lang = lang;
      for (const month of ['long', 'short'] as const) {
        const f = new NativeFormat(locales[lang], { day: 'numeric', month, timeZone: 'UTC' });
        for (const [a, b] of ranges) {
          const start = new Date(a + 'T00:00:00Z'), end = new Date(b + 'T00:00:00Z');
          const before = (a === b ? f.format(start) : f.formatRange(start, end)).replace(/\.(?=\s|,|$)/g, '');
          expect(dayRange(a, b, month)).toBe(before);
        }
      }
    }
    expect(construct.mock.calls.length).toBe(warmed);
  } finally { construct.mockRestore(); i18n.lang = previous; }
});

test('multi-day events: past 24 h the span of days, an overnight one stays one evening', () => {
  const start = at(2026, 10, 2, 10), end = at(2026, 10, 12, 18); // a casting, 2-12 November
  expect(multiDay(start, end)).toBe(true);
  expect(multiDay(start, null)).toBe(false);
  expect(multiDay(at(2026, 10, 2, 20), at(2026, 10, 3, 8))).toBe(false); // a night hackathon
  expect(multiDay(start, start + 86400)).toBe(false);                    // exactly a day: still expressible by time alone
  // ICU puts a plain, thin or no-break space (or none) around the dash and before the month, by version
  expect(daySpan(start, end)).toMatch(/^2\s*[–-]\s*12\s+\D+$/);
  expect(daySpan(at(2026, 9, 31, 10), at(2026, 10, 2, 10))).toMatch(/31\s+\D+?\s*[–-]\s*2\s+\D+/);
});

test('a last day with no time shows no end (stored as 23:59)', () => {
  const start = fromInputs('2026-11-21', '10:00');
  expect(endTime(start, fromInputs('2026-11-22', '23:59'))).toBe('');
  expect(endTime(start, fromInputs('2026-11-22', '18:00'))).toBe('18:00');
  expect(endTime(start, fromInputs('2026-11-21', '23:59'))).toBe('23:59'); // one day: typed by hand
  expect(endTime(start, null)).toBe('');
});

test("a phone clock set wrong reads the server's, to the minute; a reply without a date changes nothing", () => {
  const phone = Math.floor(Date.now() / 1000);
  serverDate(new Date(Date.now() - 3 * 3600_000).toUTCString()); // the phone is 3 hours fast
  expect(Math.abs(nowTs() - (phone - 3 * 3600))).toBeLessThan(60);
  serverDate(null);
  expect(Math.abs(nowTs() - (phone - 3 * 3600))).toBeLessThan(60);
  serverDate(new Date().toUTCString()); // set right again
  expect(Math.abs(nowTs() - phone)).toBeLessThan(60);
});
