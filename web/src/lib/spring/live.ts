// The builder's Source over the server (/api/spring, docs/spring-builder.md "API handoff"), for its lazy screen only.
import { call, query } from '../api/client';
import { i18n } from '../i18n/index.svelte';
import type { Course, Source } from './look.svelte';
import type { SpringOption, SpringPlan } from './types';

type Page = { options: SpringOption[]; next: number | null };

export function live(): Source & { byIds(ids: number[]): Promise<SpringOption[]> } {
  let term = '';
  const t = () => query({ term });
  return {
    async start() {
      const s = await call<{ term: string | null; courses: { code: string; names: Partial<Record<'ru' | 'kk' | 'en', string>> }[] }>('GET', '/spring/courses');
      term = s.term ?? '';
      const courses: Course[] = s.courses.map((c) => ({ code: c.code, title: c.names[i18n.lang] || c.names.ru || c.names.en || c.code }));
      return { term: s.term, courses };
    },
    plan: () => call<SpringPlan>('GET', '/spring/plan' + t()),
    async options(code) {
      const all: SpringOption[] = [];
      for (let after: number | null = 0; after !== null;) {
        const p: Page = await call<Page>('GET', '/spring/options' + query({ term, code, after }));
        all.push(...p.options); after = p.next;
      }
      return all;
    },
    byIds: (ids) => call<Page>('GET', '/spring/options' + query({ term, ids: ids.join(',') })).then((p) => p.options),
    save: (input) => call<SpringPlan>('PUT', '/spring/plan' + t(), input),
    add: (input) => call<{ option: SpringOption }>('POST', '/spring/options', input).then((r) => r.option),
    wrong: (id) => call<unknown>('POST', `/spring/options/${id}/wrong`, { consent: 'spring1' }).then(() => {}),
    apply: (input) => call<unknown>('POST', '/spring/apply' + t(), input).then(() => {}),
  };
}

/** a friend's link: the main week's stream ids, base 36, in a start link's 64 characters (sp_<a>-<b>-...) */
export const SHARE = /^((?:[0-9a-z]{1,6}(?:-[0-9a-z]{1,6}){0,7})?)$/;
export const shareArg = (ids: number[]): string | null => {
  const s = ids.map((id) => id.toString(36)).join('-');
  return ids.length && SHARE.test(s) ? s : null;
};
export const idsOf = (arg: string): number[] => (arg ? arg.split('-').map((x) => parseInt(x, 36)).filter((n) => n > 0) : []); // 0: no stream has it
