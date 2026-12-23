// A video's link → the network's own player for an <iframe> (News plays a club's YouTube and TikTok videos in their
// place, screens/afisha/NewsVideo.svelte). YouTube's is the no-cookie host: it sets nothing until the video starts.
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
