// Match logic/fchannel.py _visible/_clean and fchannel_polls.py _option before counting.
const HIDDEN = /[\p{Cf}\p{Co}\p{Cn}\u034f\u115f\u1160\u3164\uffa0\u{e0100}-\u{e01ef}]/gu;
const visible = (s: string): string => s.replace(HIDDEN, (c) => c === '\u200d' ? c : '');
const trim = (s: string): string => s.replace(/^[\s\u0085\u001c-\u001f]+|[\s\u0085\u001c-\u001f]+$/g, '');
export const pollOption = (s: string): string => trim(visible(s)).replace(/[\s\u0085\u001c-\u001f]+/g, ' ');
export const cleanBody = (s: string): string => trim(visible(s).replace(/[\x00\p{Cs}]/gu, ''))
  .split(/\r\n|[\n\r\v\f\u001c-\u001e\u0085\u2028\u2029]/)
  .map((line) => line.replace(/[\s\u0085\u001c-\u001f]+$/g, '')).join('\n').replace(/\n{3,}/g, '\n\n');
/** Prefix includes the server's separating newlines; only photo captions count UTF-16 units. */
export function bodyLength(text: string, photos = false, prefix = ''): number {
  const full = prefix + cleanBody(text);
  return photos ? full.length : [...full].length;
}
