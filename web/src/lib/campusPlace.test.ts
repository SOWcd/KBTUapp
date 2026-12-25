import { expect, it } from 'vitest';
import { campusPlace } from './campusPlace';

it.each([
  ['  TB   floor 5  ', 'tole', 5, ''],
  ['Tole bi, 0th floor', 'tole', 0, ''],
  ['AB 4', 'abylai', 4, ''],
  ['Abylai Khan 2', 'abylai', 2, ''],
  ['Panfilova 0', 'panfilov', 0, ''],
  ['Qazybek bi 1', 'kazybek', 1, ''],
  ['\u0422\u0411 3 \u00b7 321', 'tole', 3, '321'],
  // as people write them: a dash, nothing between, an ordinal, the floor first, a room right after the letters
  ['TB-3', 'tole', 3, ''],
  ['TB3', 'tole', 3, ''],
  ['\u0422\u0411 3-\u0439 \u044d\u0442\u0430\u0436', 'tole', 3, ''],
  ['\u0422\u0411, 3 \u044d\u0442\u0430\u0436', 'tole', 3, ''],
  ['3-\u0439 \u044d\u0442\u0430\u0436, \u0422\u043e\u043b\u0435 \u0431\u0438', 'tole', 3, ''],
  ['3rd floor, TB', 'tole', 3, ''],
  ['\u049a\u0411 2-\u0448\u0456 \u049b\u0430\u0431\u0430\u0442', 'kazybek', 2, ''],
  ['\u0422\u043e\u043b\u0435\u0431\u0438 1', 'tole', 1, ''],
  ['\u0410\u0431\u043b\u0430\u0439 \u0445\u0430\u043d 4', 'abylai', 4, ''],
  ['\u041f\u0424-4', 'panfilov', 4, ''],
  ['TB 305', 'tole', 3, '305'],
  ['\u0422\u0411 305', 'tole', 3, '305'],
  ['TB 3, 305', 'tole', 3, '305'],
  ['AB 726', 'abylai', 2, '726'],
  ['\u049a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438 2 \u049b\u0430\u0431\u0430\u0442', 'kazybek', 2, ''],
] as const)('parses the side, floor and optional room in %s', (input, side, floor, room) => {
  expect(campusPlace(input)).toEqual({ side, floor, room });
});

it.each([null, undefined, '', 'TB 6', 'AB 5', 'PF 5', 'KB 0', 'TB -1', 'TB 12',
  'TB 2.5', 'Street 3', 'prefix TB 3', 'TB 3 suffix', '305',
  'Tole bi 59', 'Tole bi 305', '\u041f\u0430\u043d\u0444\u0438\u043b\u043e\u0432\u0430 110', 'TB 3 204', 'PF 500', '\u043a\u0432 2'])('does not invent a campus side for %s', (input) => {
  expect(campusPlace(input)).toBeNull();
});
