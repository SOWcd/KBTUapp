import { afterEach, expect, it, vi } from 'vitest';
import { ApiErr } from '../../lib/api/errors';
import { at } from '../../lib/time';

const { mapFlaw, askText, say } = vi.hoisted(() => ({ mapFlaw: vi.fn(), askText: vi.fn(), say: vi.fn() }));
vi.mock('../../lib/api', async () => ({ api: { mapFlaw }, ApiErr: (await import('../../lib/api/errors')).ApiErr }));
vi.mock('../../lib/i18n/index.svelte', () => ({
  i18n: { lang: 'en' }, t: (key: string, vars?: { when: string }) => vars ? `${key}: ${vars.when}` : key,
}));
vi.mock('../../lib/tg', () => ({ haptic: { ok: vi.fn() } }));
vi.mock('../../lib/state/ui.svelte', () => ({ say }));
vi.mock('../../lib/state/session.svelte', () => ({ session: {} }));
vi.mock('../../lib/state/sheets', () => ({ sheets: { askText } }));
import { sendFlaw } from './myFlaws.svelte';

const spot = { ver: 'kbtu' as const, floor: 1, u: 0.4, v: 0.3, px: 540, py: 440 };
afterEach(() => { vi.resetAllMocks(); vi.useRealTimers(); });

it.each([
  [at(2026, 11, 9, 21, 15), 'common.today · 21:15'],
  [at(2026, 11, 9, 21, 15) + 1, 'common.today · 21:16'],
  [at(2026, 11, 9, 23, 59) + 30, 'common.tomorrow · 00:00'],
])('shows the daily limit and the next available minute (%s), without adding a pin', async (retry, when) => {
  vi.useFakeTimers();
  vi.setSystemTime(at(2026, 11, 9, 20) * 1000);
  askText.mockResolvedValue('wrong door');
  // Rounding up at midnight must also advance the day, never promise a slot before it opens.
  mapFlaw.mockRejectedValue(new ApiErr('rate_limited', 'map_flaws_daily', { retry }));
  expect(await sendFlaw(spot)).toBeNull();
  expect(say).toHaveBeenCalledExactlyOnceWith(`map.flawLimit: ${when}`, 'warning_3d');
});

it.each([
  new ApiErr('bad_input'), new ApiErr('rate_limited'), new Error('offline'),
  new ApiErr('rate_limited', 'another_limit', { retry: at(2026, 11, 9, 21, 15) }),
  new ApiErr('bad_input', 'map_flaws_daily', { retry: at(2026, 11, 9, 21, 15) }),
  new ApiErr('rate_limited', 'map_flaws_daily'),
  new ApiErr('rate_limited', 'map_flaws_daily', { retry: NaN }),
])('keeps the generic toast for other errors or a missing reset time (%s)', async (error) => {
  askText.mockResolvedValue('wrong door');
  mapFlaw.mockRejectedValue(error);
  expect(await sendFlaw(spot)).toBeNull();
  expect(say).toHaveBeenCalledExactlyOnceWith('common.error', 'warning_3d');
});
