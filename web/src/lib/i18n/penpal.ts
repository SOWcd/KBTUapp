// The pen pal's reveal words (screens/sheets/Penpal.svelte), in their own file as mafia.ts's are.
import { i18n, show } from './index.svelte';

const lines = [
  ['ask', 'Показать собеседнику мой Telegram, если он тоже согласится?', 'Екеуіміз де келіссек, әңгімелесушіме Telegram-дағы @username-імді көрсетейін бе?', 'Share my Telegram @username if my pen pal agrees too?'],
  ['yes', 'Да, покажи', 'Иә, көрсет', 'Yes, show it'],
  ['no', 'Нет', 'Жоқ', 'No'],
  ['until', 'Можно передумать до 1 января, 12:00. Если вы оба скажете «да», увидите Telegram друг друга, а без ответа — никогда.',
    '1 қаңтар, 12:00-ге дейін ойыңды өзгерте аласың. Екеуің де «иә» десеңдер, бір-біріңнің Telegram-ын көресіңдер, ал жауапсыз — ешқашан.',
    'You can change your mind until Jan 1, 12:00. If you both say yes, you will see each other\'s Telegram; with no answer, never.'],
  ['noHandle', 'У тебя нет @username в Telegram: добавь его в настройках Telegram, иначе собеседник ничего не увидит.',
    'Telegram-да @username жоқ: оны Telegram баптауларында қос, әйтпесе әңгімелесуші ештеңе көрмейді.',
    'You have no Telegram @username: add one in Telegram settings, or your pen pal will see nothing.'],
  ['is', 'Твой собеседник', 'Сенің әңгімелесушің', 'Your pen pal'],
  ['noName', 'Вы оба согласились, но у собеседника нет @username в Telegram.', 'Екеуің де келістіңдер, бірақ әңгімелесушінің Telegram-да @username жоқ.', 'You both agreed, but your pen pal has no Telegram @username.'],
  ['secret', 'Собеседник останется тайной', 'Әңгімелесуші құпия болып қалады', 'Your pen pal stays a secret'],
] as const;

const words = Object.fromEntries(lines.map(([key, ru, kk, en]) => [key, { ru, kk, en }]));
export type PenpalWord = typeof lines[number][0];
export const pw = (key: PenpalWord) => show(words[key][i18n.lang]);
