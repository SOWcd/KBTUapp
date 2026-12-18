// "Is this you?" from an organisation's list (screens/profile/Claims.svelte): with its own lazy chunk, never in the
// start's dictionary. These words are the consent: a new wording is a new version (server claims.CONSENT).
import { i18n, show } from './index.svelte';

const lines = [
  ['title', 'Это ты?', 'Бұл сен бе?', 'Is this you?'],
  ['text', 'В списке от «{org}» есть данные о тебе. Добавить их в профиль?', '«{org}» берген тізімде сен туралы дерек бар. Профиліңе қосайық па?',
    'A list from “{org}” has data about you. Add it to your profile?'],
  ['instead', '{next} вместо {now}', '{now} орнына {next}', '{next} instead of {now}'],
  ['note', 'Без твоего «Да» ничего не добавим. «Не я» сразу удалит запись.', '«Иә» деп баспасаң, ештеңе қосылмайды. «Мен емеспін» жазбаны бірден жояды.',
    'Nothing is added until you tap Yes. Not me deletes it at once.'],
  ['yes', 'Да', 'Иә', 'Yes'],
  ['no', 'Нет', 'Жоқ', 'No'],
  ['notMe', 'Не я', 'Мен емеспін', 'Not me'],
  ['saved', 'Добавили в профиль', 'Профильге қосылды', 'Added to your profile'],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export const lw = (key: typeof lines[number][0], vars?: Record<string, string | number>) => show(words[key][i18n.lang], undefined, vars);
