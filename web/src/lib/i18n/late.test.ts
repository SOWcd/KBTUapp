// The production build moves some words out of the start (tools/late-words.ts): none may be lost or changed on the way.
import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { FAMILIES, split } from '../../../tools/late-words';
import ru from './ru';
import kk from './kk';
import en from './en';

const object = (entries: string): Record<string, unknown> => new Function(`return {${entries}}`)();

it.each(Object.entries({ ru, kk, en }))('%s: every word is in the start or in its family, unchanged', (lang, dict) => {
  const { rest, late } = split(readFileSync(new URL(`./${lang}.ts`, import.meta.url), 'utf8'));
  // the start's part: the object as written, its map names (...RU_SPOTS) aside
  const start = object(rest.slice(rest.indexOf('= {') + 3, rest.lastIndexOf('\n}')).replace(/\.\.\.\w+_SPOTS,/, ''));
  const moved = object(Object.values(late).join(''));
  expect(FAMILIES.filter((f) => !late[f])).toEqual([]);
  expect(Object.keys(start).filter((k) => FAMILIES.includes(k.split('.')[0]))).toEqual([]);
  expect({ ...start, ...moved }).toEqual(Object.fromEntries(Object.entries(dict).filter(([k]) => !k.startsWith('route.spot.'))));
});
