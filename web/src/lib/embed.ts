import type { Post } from './api';
import { videoLinks } from './social';

// A video's link → the network's own player for an <iframe> (News and the Feed play a club's YouTube and TikTok videos in
// their place, screens/afisha/NewsVideo.svelte). YouTube's is the no-cookie host: it sets nothing until the video starts.
// A link that names no video (a channel, a profile, a vm.tiktok.com short link) has no player: it stays a link.
export type Player = { kind: 'youtube' | 'tiktok'; src: string; tall: boolean };

const YT_ID = /^[\w-]{11}$/;
export function player(url: string): Player | null {
  let u: URL;
  try { u = new URL(url); } catch { return null; }
  if (u.protocol !== 'https:') return null;
  const host = u.hostname.replace(/^(www|m)\./, ''), [, a, b, c] = u.pathname.split('/');
  if (host === 'youtu.be' || host === 'youtube.com') {
    const id = host === 'youtu.be' ? a : a === 'watch' ? u.searchParams.get('v') : ['shorts', 'live', 'embed'].includes(a) ? b : null;
    return id && YT_ID.test(id) ? { kind: 'youtube', tall: a === 'shorts', src: `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&playsinline=1&rel=0` } : null;
  }
  if (host === 'tiktok.com' && a?.startsWith('@') && b === 'video' && /^\d{6,25}$/.test(c ?? ''))
    return { kind: 'tiktok', tall: true, src: `https://www.tiktok.com/player/v1/${c}?autoplay=1&rel=0&description=0&music_info=0` };
  return null;
}

/** A club's post that is a YouTube or TikTok video: its first video link, when that names a video. */
export function clip(p: Pick<Post, 'body' | 'titleFmt' | 'fmt' | 'tg'>): { url: string; label: string; player: Player } | null {
  if (p.titleFmt || p.fmt || p.tg) return null;
  const l = videoLinks(p.body)[0], pl = l && player(l.url);
  return pl ? { url: l.url, label: l.label, player: pl } : null;
}

/** A post's picture on a full screen is shown whole, not filling it, unless it is about as tall as the screen itself: a
 *  poster or a wide cover would lose its words at the sides. */
export const whole = (m: { w: number; h: number }): boolean => m.w > m.h * 0.7;
