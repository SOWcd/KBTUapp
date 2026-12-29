// Language: the person's explicit choice → their Telegram language → Russian.
// `i18n.lang` is reactive state, so every t() in a template re-renders when it changes —
// no reload (a reload looks like a crash).
import { rebrand } from '../brand';
import type { Dict, Key, Plural } from './ru';
import { tg } from '../tg';
import { campusPlace, EVENT_BUILDINGS, type CampusPlace } from '../campusPlace';
import { namedSpot } from '../map';
import { LATE } from './late';

export type Lang = 'ru' | 'kk' | 'en';
export const LANGS: Lang[] = ['ru', 'kk', 'en'];
export const LANG_FULL: Record<Lang, string> = { ru: 'Русский', kk: 'Қазақша', en: 'English' };
export type { Key };

// Each language is a chunk of its own (Russian was a third of the start, and a Kazakh or English student loaded it for
// nothing: kk.ts and en.ts are typed as the whole Dict, so they miss no key). The app's language is loaded before the
// first render (main.ts; index.html preloads it with the entry), the others with Settings.
const DICTS: Partial<Record<Lang, Dict>> = {};
const LOAD: Record<Lang, () => Promise<{ default: Dict }>> = { ru: () => import('./ru'), kk: () => import('./kk'), en: () => import('./en') };
const KEY = 'kb-lang';

/** Resolves once the language's dictionary is in memory (at once for one already there). */
export function loadLang(lang: Lang): Promise<void> {
  if (DICTS[lang]) return Promise.resolve();
  return LOAD[lang]().then((m) => { DICTS[lang] = m.default; });
}

function detect(): Lang {
  try {
    const saved = localStorage.getItem(KEY) as Lang | null;
    if (saved && LANGS.includes(saved)) return saved;
  } catch { /* storage blocked */ }
  // outside Telegram (the Android and iPhone apps, a browser) the phone's language: a store reviewer reads English
  const code = (tg.user?.language_code || navigator.language || '').slice(0, 2) as Lang;
  return LANGS.includes(code) ? code : 'ru';
}

export const i18n = $state({ lang: detect() });

export function setLang(lang: Lang): void {
  i18n.lang = lang;
  try { localStorage.setItem(KEY, lang); } catch { /* storage blocked */ }
  document.documentElement.lang = lang;
}

const rules: Record<Lang, Intl.PluralRules> = {
  ru: new Intl.PluralRules('ru'),
  kk: new Intl.PluralRules('kk'),
  en: new Intl.PluralRules('en'),
};

function fill(s: string, vars?: Record<string, string | number>): string {
  if (__BRAND__) s = rebrand(s, __BRAND__); // (the build's own constant: KBTU's build drops the line) before the holes are filled: a person's own words are never renamed
  return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s;
}

/** One entry as t() shows it (no n) or tn() (a count): also the staff words' (./staff). */
export function show(e: string | Plural, n?: number, vars?: Record<string, string | number>): string {
  if (n === undefined) return fill(typeof e === 'string' ? e : e.other, vars);
  if (typeof e === 'string') return fill(e, { n, ...vars });
  const cat = rules[i18n.lang].select(n) as keyof Plural;
  return fill(e[cat] ?? e.other, { n: fmtNum(n), ...vars });
}

/** Plain string. Plural entries need tn(). */
// (Russian when the app's language failed to load: main.ts falls back to it; the key itself only before any has loaded)
const entry = (key: Key): string | Plural => DICTS[i18n.lang]?.[key] ?? LATE[i18n.lang][key] ?? DICTS.ru?.[key] ?? key;

export function t(key: Key, vars?: Record<string, string | number>): string {
  return show(entry(key), undefined, vars);
}

/** Counted string: picks one / few / many / other by the language's own rules; {n} is the count. */
export function tn(key: Key, n: number, vars?: Record<string, string | number>): string {
  return show(entry(key), n, vars);
}

const nums: Partial<Record<Lang, Intl.NumberFormat>> = {};
/** 3 000, 12 400 — grouped the local way. */
export function fmtNum(n: number): string {
  const f = (nums[i18n.lang] ??= new Intl.NumberFormat(i18n.lang === 'en' ? 'en-US' : i18n.lang));
  return f.format(n);
}

/** Tenge amount: «3 000 ₸». */
/** An event's place as shown; empty while it's to be confirmed (a room asked of DMP by memo) */
export function placeOf(place: string, online?: boolean): string {
  if (place === EVENT_BUILDINGS.bldg2) return t('ed.placeBuilding2');
  if (place === EVENT_BUILDINGS.dorm) return t('ed.placeDorm');
  const campus = campusPlace(place), spot = !campus && place ? namedSpot(place) : null;
  if (spot) return t(`route.spot.${spot.k}` as Key);
  return campus ? campusPlaceLabel(campus) : place || t(online ? 'event.online' : 'event.placeTba');
}

export function campusPlaceLabel({ side, floor, room }: CampusPlace): string {
  return `${t(`campus.code.${side}`)} · ${t('route.floor', { n: floor })}${room ? ` · ${room}` : ''}`;
}
/** A class's subject in the app's language when a portal page in it was sent (or the old sign-in brought it), else the last page's */
export const subjectOf = (c: { subject: string; names?: Partial<Record<Lang, string>> | null }): string => c.names?.[i18n.lang] || c.subject;

export function money(n: number): string {
  // always grouped with a no-break space: «1 500 ₸» (Russian rules leave 4-digit numbers ungrouped)
  return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00a0') + '\u00a0₸';
}

/** "Dana is going" · "Dana, Arman are going" · "Dana, Arman and 3 more". */
export function friendsLine(names: string[], past = false): string {
  if (past) return t('event.friendsWent', { names: names.length > 2 ? t('event.goingWith', { names: names.slice(0, 2).join(', '), n: names.length - 2 }) : names.join(', ') });
  if (names.length === 1) return t('event.friendGoes', { name: names[0] });
  if (names.length === 2) return t('event.friendsGo', { names: names.join(', ') });
  return t('event.goingWith', { names: names.slice(0, 2).join(', '), n: names.length - 2 });
}
