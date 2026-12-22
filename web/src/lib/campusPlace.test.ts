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
  ['\u049a\u0430\u0437\u044b\u0431\u0435\u043a \u0431\u0438 2 \u049b\u0430\u0431\u0430\u0442', 'kazybek', 2, ''],
] as const)('parses the side, floor and optional room in %s', (input, side, floor, room) => {
  expect(campusPlace(input)).toEqual({ side, floor, room });
});

it.each([null, undefined, '', 'TB 6', 'AB 5', 'PF 5', 'KB 0', 'TB -1', 'TB 12',
  'TB 2.5', 'Street 3', 'prefix TB 3', 'TB 3 suffix', '305'])('does not invent a campus side for %s', (input) => {
  expect(campusPlace(input)).toBeNull();
});
