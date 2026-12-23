// fw(): t() that also knows the words of the Forum's second look (forumb.ru.ts). Like club.ts, they stay out of the
// start bundle: the look's chunk carries them. Every other key falls through.
import { i18n, show, t, type Key } from './index.svelte';
import ru, { type ForumbKey } from './forumb.ru';
import kk from './forumb.kk';
import en from './forumb.en';

const WORDS = { ru, kk, en };

export function fw(key: Key | ForumbKey, vars?: Record<string, string | number>): string {
  return key in ru ? show(WORDS[i18n.lang][key as ForumbKey] ?? ru[key as ForumbKey], undefined, vars) : t(key as Key, vars);
}
