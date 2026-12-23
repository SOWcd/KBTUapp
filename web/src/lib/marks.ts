// A club's word on a member (server logic/marks.py): the qualities' names and the line an application shows.
import type { MarkNote, Quality } from './api';
import { i18n, t } from './i18n/index.svelte';

export const qualityName = (q: Quality): string => t(`qual.${q}`);

/** "FACES notes: responsibility, languages" */
export const noteLine = (n: MarkNote): string =>
  t('qual.line', { club: n.club, list: n.marks.map((q) => qualityName(q).toLocaleLowerCase(i18n.lang)).join(', ') });
