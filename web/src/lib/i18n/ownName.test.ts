import { expect, test } from 'vitest';
import { ownName } from './ownName';

const s = { firstName: 'Дана', lastName: 'Тестова', middleName: 'Ержановна' };
test('a question for my own name comes filled in, any other stays empty', () => {
  expect(ownName('Имя и фамилия', s)).toBe('Дана Тестова');
  expect(ownName('Фамилия, имя:', s)).toBe('Тестова Дана');
  expect(ownName('Ф.И.О.', s)).toBe('Тестова Дана Ержановна');
  expect(ownName('Ваше ФИО', { ...s, middleName: null })).toBe('Тестова Дана');
  expect(ownName('Аты-жөніңіз', s)).toBe('Тестова Дана Ержановна');
  expect(ownName('Full name', s)).toBe('Дана Тестова');
  expect(ownName('Имя', s)).toBe('Дана');
  for (const q of ['Ник на chess.com', 'Название команды', 'ФИО на английском (как в паспорте)', 'Имя питомца']) expect(ownName(q, s)).toBe('');
  expect(ownName('Имя и фамилия', null)).toBe('');
});
