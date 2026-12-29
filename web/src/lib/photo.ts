import type { CoverFormat } from './api/types';

// How a cover is shown. What is done to a photo's file (shrinking, aiming): photoFile.ts, out of the start bundle.

/** CSS object-position for a cover's focus (the point every frame keeps in view); '' = the middle. */
export const focusPos = (m: { focus?: [number, number] | null } | null | undefined): string =>
  m?.focus ? `${m.focus[0] * 100}% ${m.focus[1] * 100}%` : '';

/** A post's picture on a full screen is shown whole, not filling it, unless it is about as tall as the screen itself: a
 *  poster or a wide cover would lose its words at the sides. */
export const whole = (m: { w: number; h: number }): boolean => m.w > m.h * 0.7;

type Framed = { focus?: [number, number] | null; formats?: Partial<Record<CoverFormat, object>> };
/** An event's cover as one format shows it: that format's own photo or its own crop over the one cover. */
export function coverFor<M extends Framed>(cover: M | null | undefined, fmt: CoverFormat): M | null {
  const own = cover?.formats?.[fmt];
  return cover ? (own ? { ...cover, ...own } : cover) : null;
}

const THUMB = 480; // the small file's longer side (server media.py store)
/** The file of a photo for a square frame `css` px wide that it covers: the small one where it has a pixel for each of
 *  the screen's, else the full one, so it is never softer than the screen can show. */
export function squareFile(m: { url: string; thumb: string; w: number; h: number }, css: number, dpr = devicePixelRatio): string {
  const k = Math.min(1, THUMB / Math.max(m.w, m.h));
  return Math.min(m.w, m.h) * k >= css * dpr ? m.thumb : m.url;
}
