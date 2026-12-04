import { describe, expect, it } from 'vitest';
import { APP_NAME, BRAND, rebrand } from './brand';
import ru from './i18n/ru';
import kk from './i18n/kk';
import en from './i18n/en';

const b = { name: 'Unorta', short: 'AITU' };

describe('brand', () => {
  it('is KBTU when the build names none', () => {
    expect(BRAND).toBeNull();
    expect(APP_NAME).toBe('KBTU App');
  });
  it('renames the app and the university, never a handle', () => {
    expect(rebrand('KBTU App', b)).toBe('Unorta');
    expect(rebrand('Telegram \u2192 KBTU\u00a0App. Sign in with KBTU', b)).toBe('Telegram \u2192 Unorta. Sign in with AITU');
    expect(rebrand('\u0441\u0442\u0443\u0434\u0435\u043d\u0442\u044b \u041a\u0411\u0422\u0423, \u049a\u0411\u0422\u0423-\u0493\u0430', b)).toBe('\u0441\u0442\u0443\u0434\u0435\u043d\u0442\u044b AITU, AITU-\u0493\u0430');
    expect(rebrand('the post leaves @KBTUevents', b)).toBe('the post leaves @KBTUevents');
  });
  it('leaves no KBTU in any string but the handles', () => {
    for (const dict of [ru, kk, en]) for (const [k, v] of Object.entries(dict)) {
      const left = (typeof v === 'string' ? [v] : Object.values(v)).map((s) => rebrand(s, b).replace(/@KBTU\w+/g, '')).filter((s) => /KBTU|\u0411\u0422\u0423/.test(s));
      expect(left, k).toEqual([]);
    }
  });
});
