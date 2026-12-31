import type { ChannelFeedPost } from '../../lib/api';

/** A lifted already-read post can precede unread ones. The old separator belongs after ALL unread messages. */
export function channelReadFrom(posts: ChannelFeedPost[], seen: number | null): number | null {
  if (!seen) return null;
  let last = -1, other = false;
  for (const [i, p] of posts.entries()) if (p.status === 'live' && (p.msg ?? 0) > seen) {
    last = i;
    other ||= !p.mine || p.anon;
  }
  return other ? posts.slice(last + 1).find((p) => p.status === 'live' && !!p.msg && p.msg <= seen)?.id ?? null : null;
}
