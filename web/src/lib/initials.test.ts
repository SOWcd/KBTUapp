import { expect, test } from 'vitest';
import { initials } from './initials';

test('two whole characters from the first two words', () => {
  expect(initials('Ivan Petrov Sidorov')).toBe('IP');
  expect(initials(' \u0430\u0439 \u0431\u0435\u043a ')).toBe('\u0410\u0411');
  expect(initials('🔥 Aidar')).toBe('🔥A'); // not a lone surrogate (a broken glyph)
  expect(initials('')).toBe('');
});
