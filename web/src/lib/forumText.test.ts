import { expect, it } from 'vitest';
import { bodyLength, cleanBody, pollOption } from './forumText';
import { headOf } from './build';

it('keeps joined poll emoji and counts their code points', () => {
  const family = '\u{1f468}\u200d\u{1f469}\u200d\u{1f467}\u200d\u{1f466}';
  expect(pollOption(family)).toBe(family);
  expect([...pollOption(family)].length).toBe(7);
  expect([...pollOption(family.repeat(11))].length).toBe(77);
  expect([...pollOption(family.repeat(12))].length).toBe(84);
  expect(pollOption('\u{1f468}\u200d\u{1f4bb}')).not.toBe(pollOption('\u{1f468}\u{1f4bb}'));
  expect(pollOption(' \u200b one\t\u0085 two \ue000 ')).toBe('one two');
});

it('counts posts and poll questions in code points, photo captions in UTF-16', () => {
  const emoji = '\u{1f600}';
  expect(bodyLength(emoji.repeat(1000))).toBe(1000);
  expect(bodyLength(emoji.repeat(1001))).toBe(1001);
  expect(bodyLength(emoji.repeat(300))).toBe(300);
  expect(bodyLength(emoji.repeat(301))).toBe(301);
  expect(bodyLength(emoji.repeat(450), true)).toBe(900);
  expect(bodyLength(emoji.repeat(451), true)).toBe(902);
});

it('counts the normalized body and the server heading, including its separating lines', () => {
  const body = ' \u200bA\u0000\ud800\r\nB \n\n\nC\u001f ';
  expect(cleanBody(body)).toBe('A\nB\n\nC');
  expect(bodyLength(body)).toBe(6);
  for (const prefix of ['\u{1f4da} Calculus\n\n', headOf({ x: 12, y: 64, z: -34, world: 'nether' }) + '\n\n']) {
    expect(bodyLength('x'.repeat(1000 - [...prefix].length), false, prefix)).toBe(1000);
    expect(bodyLength('x'.repeat(1001 - [...prefix].length), false, prefix)).toBe(1001);
    expect(bodyLength('x'.repeat(900 - prefix.length), true, prefix)).toBe(900);
    expect(bodyLength('x'.repeat(901 - prefix.length), true, prefix)).toBe(901);
  }
});
