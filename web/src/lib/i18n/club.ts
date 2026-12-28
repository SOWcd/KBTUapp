// cw() and cwn(), "club words": t() and tn() that also know the club screens' words (club.ru.ts: recruitment rounds,
// join questions, the memo to DMP, the Clubs tab). Like staff.ts, they stay out of the start bundle: a screen that imports this module
// carries them in its own chunk, so they are in memory before any of its cw() calls run. Every other key falls through.
import { i18n, show, t, tn, type Key } from './index.svelte';
import ru, { type ClubKey } from './club.ru';
import kk from './club.kk';
import en from './club.en';

export type { ClubKey };
const CLUB = { ru, kk, en };
const ours = (key: Key | ClubKey): key is ClubKey => key in ru;

export function cw(key: Key | ClubKey, vars?: Record<string, string | number>): string {
  return ours(key) ? show(CLUB[i18n.lang][key] ?? ru[key], undefined, vars) : t(key, vars);
}

export function cwn(key: Key | ClubKey, n: number, vars?: Record<string, string | number>): string {
  return ours(key) ? show(CLUB[i18n.lang][key] ?? ru[key], n, vars) : tn(key, n, vars);
}
