import { expect, it, vi } from 'vitest';
vi.mock('./client', () => ({ call: vi.fn() }));
import { isTeamsLink } from './akoTeam';

it('accepts exactly the server Teams hosts, path characters and total length', () => {
  const prefix = 'https://teams.microsoft.com/';
  for (const link of [prefix + 'l/meetup-join/a?context=%7B%7D', 'https://teams.live.com/meet/123', prefix + 'x'.repeat(500 - prefix.length)])
    expect(isTeamsLink(link), link).toBe(true);
  for (const link of ['https://zoom.us/j/123', 'https://teams.microsoft.com', prefix, prefix + 'l\\x', prefix + '\u00e9',
    prefix + 'a b', prefix + 'a\n', 'HTTPS://teams.microsoft.com/l/x', 'https://teams.microsoft.com.evil.example/l/x', prefix + 'x'.repeat(501 - prefix.length)])
    expect(isTeamsLink(link), link).toBe(false);
});
