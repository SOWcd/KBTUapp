// The AI accounts sheet's clock (screens/admin/AiLimits.svelte). The blob is pushed from the creator's machine now and
// then, so a reset it names can already be past when the sheet is read: that window has started over.
import type { AiMeter } from './api/types';

const at = (iso: string) => Math.floor(Date.parse(iso) / 1000);

/** Seconds to a meter's reset; null: no reset, an unreadable one, or one already past (nothing to count down) */
export function resetIn(m: AiMeter | null | undefined, now: number): number | null {
  const s = m?.reset ? at(m.reset) - now : NaN;
  return s > 0 ? s : null;
}

/** The week is used up: 100 % and its reset still ahead (or unknown). Past its reset the pushed 100 % is last week's. */
export const spentWeek = (m: AiMeter | null | undefined, now: number): boolean =>
  !!m && m.pct >= 100 && !(m.reset && at(m.reset) <= now);
