// The guest-list suggestion's words (lib/suggested.ts): with its own lazy chunk, never in the start's dictionary.
import { i18n, show } from './index.svelte';

const lines = [
  ['phone', 'Это твой номер?', 'Бұл сенің нөмірің бе?', 'Is this your number?'],
  ['all', 'Это твои данные?', 'Бұл сенің деректерің бе?', 'Are these your details?'],
  ['text', 'Из списка гостей «{event}». Сохраним в профиле, только если подтвердишь.', '«{event}» қонақтар тізімінен алынды. Растасаң ғана профильге сақтаймыз.',
    'From the guest list of “{event}”. Saved to your profile only if you confirm.'],
  ['yes', 'Да', 'Иә', 'Yes'],
  ['no', 'Не мой', 'Менікі емес', 'Not mine'],
  ['noAll', 'Не моё', 'Менікі емес', 'Not mine'],
  ['saved', 'Сохранили в профиле', 'Профильге сақталды', 'Saved to your profile'],
] as const;
const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export const lw = (key: typeof lines[number][0], vars?: Record<string, string | number>) => show(words[key][i18n.lang], undefined, vars);
