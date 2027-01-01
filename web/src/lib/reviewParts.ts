// Apart from lib/subjects: that file is in the start bundle, the subject's card is not.
import { reviewText } from './subjects';

/** A review as its card shows it: the answers on top, then the free words. Told by their shape, not by the labels: a
 *  review is written in its writer's language, whatever mine is. */
export function reviewParts(body: string): { answers: [string, string][]; words: string } {
  const lines = reviewText(body).split('\n'), answers: [string, string][] = [];
  for (let m; answers.length < 5 && (m = /^([^:]{2,24}): (.+)$/.exec(lines[0] ?? '')); lines.shift()) answers.push([m[1], m[2]]);
  return { answers, words: lines.join('\n').trim() };
}
