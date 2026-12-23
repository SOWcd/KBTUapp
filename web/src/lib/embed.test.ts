import { expect, it } from 'vitest';
import { player } from './embed';

it('a YouTube video in any of its addresses plays on the no-cookie host', () => {
  const src = 'https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1&playsinline=1&rel=0';
  for (const url of ['https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://youtube.com/watch?v=dQw4w9WgXcQ&t=10s', 'https://m.youtube.com/watch?v=dQw4w9WgXcQ',
    'https://youtu.be/dQw4w9WgXcQ?si=abc', 'https://www.youtube.com/live/dQw4w9WgXcQ'])
    expect(player(url), url).toEqual({ kind: 'youtube', tall: false, src });
  expect(player('https://www.youtube.com/shorts/dQw4w9WgXcQ')).toEqual({ kind: 'youtube', tall: true, src });
});

it('a TikTok video plays in TikTok\'s player, upright', () => {
  expect(player('https://www.tiktok.com/@club/video/7412345678901234567?lang=en')).toEqual({ kind: 'tiktok', tall: true,
    src: 'https://www.tiktok.com/player/v1/7412345678901234567?autoplay=1&rel=0&description=0&music_info=0' });
});

it('anything that names no video stays a link', () => {
  for (const url of ['https://www.youtube.com/@club', 'https://www.youtube.com/watch?v=short', 'https://youtu.be/', 'https://vm.tiktok.com/ZMabc/',
    'https://www.tiktok.com/@club', 'https://www.tiktok.com/@club/video/abc', 'http://youtu.be/dQw4w9WgXcQ', 'https://notyoutube.com/watch?v=dQw4w9WgXcQ',
    'https://youtube.com.evil.kz/watch?v=dQw4w9WgXcQ', 'https://www.youtube.com/embed/dQw4w9WgXcQ"onload=x', 'https://www.instagram.com/reel/abc/', 'not a link'])
    expect(player(url), url).toBeNull();
});
